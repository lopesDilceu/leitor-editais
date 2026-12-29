"""Processa um job por vez, em um processo filho.

O filho deixa a API livre durante a leitura e impede que um PDF defeituoso
derrube o servidor.
"""

import logging
import multiprocessing
import threading
import time
from collections.abc import Callable
from multiprocessing.connection import Connection
from pathlib import Path

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.models import Document, Job
from app.reading.models import ReadingError
from app.reading.pipeline import read_pdf

logger = logging.getLogger("uvicorn.error")

MAX_ATTEMPTS = 2
TIMEOUT_SECONDS = 60 * 60


def _read_in_child(path: Path, filename: str, connection: Connection) -> None:
    try:
        reading = read_pdf(path, filename, lambda *step: connection.send(("progress", step)))
        connection.send(("result", reading.model_dump_json()))
    except ReadingError as error:
        connection.send(("error", str(error)))
    except Exception:
        logging.exception("Falha ao ler o PDF")
        connection.send(("error", "Erro inesperado ao ler o PDF. Veja os logs do container."))


class Worker:
    def __init__(self, engine: Engine, pdf_dir: Path, target: Callable = _read_in_child):
        self._engine = engine
        self._pdf_dir = pdf_dir
        self._target = target
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="worker", daemon=True)

    def start(self) -> None:
        self._recover()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self._thread.join(timeout=8)

    def notify(self) -> None:
        self._wake.set()

    def _recover(self) -> None:
        """Retoma o job interrompido; se já falhou assim antes, desiste."""
        with Session(self._engine) as session, session.begin():
            for job in session.scalars(select(Job).where(Job.status == "processing")):
                if job.attempts >= MAX_ATTEMPTS:
                    job.status = "failed"
                    job.error = "A leitura foi interrompida mais de uma vez."
                else:
                    job.status, job.stage, job.done, job.total = "queued", "", 0, 0

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            try:
                worked = self._process_next()
            except Exception:
                logger.exception("Erro no worker")
                worked = False
            if not worked:
                self._wake.wait(timeout=5)

    def _process_next(self) -> bool:
        with Session(self._engine) as session, session.begin():
            job = session.scalar(
                select(Job).where(Job.status == "queued").order_by(Job.queued_at, Job.id).limit(1)
            )
            if job is None:
                return False
            job.status, job.stage, job.error = "processing", "Abrindo o PDF", None
            job.done = job.total = 0
            job.attempts += 1
            job_id, document_id = job.id, job.document_id
            path = self._pdf_dir / f"{job.document.sha256}.pdf"
            filename = job.document.filename

        kind, value = self._read(job_id, path, filename)
        if kind == "stopped":  # o _recover retoma na próxima inicialização
            return False
        with Session(self._engine) as session, session.begin():
            if kind == "result":
                session.execute(
                    update(Document).where(Document.id == document_id).values(reading=value)
                )
                session.execute(update(Job).where(Job.id == job_id).values(status="done"))
            else:
                session.execute(
                    update(Job).where(Job.id == job_id).values(status="failed", error=value)
                )
        return True

    def _read(self, job_id: int, path: Path, filename: str) -> tuple[str, str]:
        # "spawn": o filho não herda conexões do banco nem threads.
        context = multiprocessing.get_context("spawn")
        receiver, sender = context.Pipe(duplex=False)
        child = context.Process(target=self._target, args=(path, filename, sender), daemon=True)
        child.start()
        sender.close()
        started = time.monotonic()
        saved_at = 0.0
        saved_stage = None
        try:
            while True:
                if self._stop.is_set():
                    return "stopped", ""
                if time.monotonic() - started > TIMEOUT_SECONDS:
                    return "error", "A leitura passou do tempo limite de uma hora."
                if not receiver.poll(0.5):
                    continue
                try:
                    kind, value = receiver.recv()
                except EOFError:
                    return "error", "A leitura parou de repente. O PDF pode estar com defeito."
                if kind != "progress":
                    return kind, value
                stage, done, total = value
                # Grava no máximo três vezes por segundo.
                if stage == saved_stage and time.monotonic() - saved_at < 0.3:
                    continue
                saved_stage, saved_at = stage, time.monotonic()
                with Session(self._engine) as session, session.begin():
                    session.execute(
                        update(Job)
                        .where(Job.id == job_id)
                        .values(stage=stage, done=done, total=total)
                    )
        finally:
            if child.is_alive():
                child.join(timeout=1)
            if child.is_alive():
                child.terminate()
                child.join(timeout=3)
            if child.is_alive():
                child.kill()
            receiver.close()
