import hashlib
import os
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Document, Job, now
from app.reading.models import Reading, ReadingError
from app.reading.pipeline import inspect_pdf
from app.worker import Worker

router = APIRouter(prefix="/api/documents", tags=["documents"])


class JobOut(BaseModel):
    status: Literal["queued", "processing", "done", "failed"]
    stage: str
    done: int
    total: int
    error: str | None


class DocumentOut(BaseModel):
    id: int
    filename: str
    size: int
    page_count: int
    created_at: datetime
    job: JobOut


class UploadOut(BaseModel):
    document: DocumentOut
    # O mesmo arquivo já tinha sido enviado; nada foi processado de novo.
    duplicate: bool


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_worker(request: Request) -> Worker:
    return request.app.state.worker


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
WorkerDep = Annotated[Worker, Depends(get_worker)]


def get_document(document_id: int, session: SessionDep) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(404, "Edital não encontrado.")
    return document


DocumentDep = Annotated[Document, Depends(get_document)]


def _out(document: Document) -> DocumentOut:
    job = document.job
    return DocumentOut(
        id=document.id,
        filename=document.filename,
        size=document.size,
        page_count=document.page_count,
        created_at=document.created_at.replace(tzinfo=UTC),
        job=JobOut(
            status=job.status, stage=job.stage, done=job.done, total=job.total, error=job.error
        ),
    )


def _pdf_path(settings: Settings, document: Document) -> Path:
    return settings.pdf_dir / f"{document.sha256}.pdf"


def _find_by_hash(session: Session, sha256: str) -> Document | None:
    return session.scalar(select(Document).where(Document.sha256 == sha256))


@router.get("", operation_id="listDocuments")
def list_documents(session: SessionDep) -> list[DocumentOut]:
    query = select(Document).order_by(Document.created_at.desc(), Document.id.desc())
    return [_out(document) for document in session.scalars(query)]


@router.post("", operation_id="uploadDocument", status_code=201)
def upload_document(
    file: UploadFile,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    worker: WorkerDep,
) -> UploadOut:
    limit = settings.max_upload_mb * 1024 * 1024
    digest, size = hashlib.sha256(), 0
    settings.pdf_dir.mkdir(parents=True, exist_ok=True)
    # Na mesma pasta do destino, para a troca de nome ser atômica.
    descriptor, name = tempfile.mkstemp(dir=settings.pdf_dir, suffix=".upload")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"O arquivo passa de {settings.max_upload_mb} MB.")
                digest.update(chunk)
                output.write(chunk)
        sha256 = digest.hexdigest()
        if existing := _find_by_hash(session, sha256):
            response.status_code = 200
            return UploadOut(document=_out(existing), duplicate=True)
        try:
            page_count = inspect_pdf(temporary).page_count
        except ReadingError as error:
            raise HTTPException(422, str(error)) from error

        filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
        document = Document(
            filename=filename or "edital.pdf", sha256=sha256, size=size, page_count=page_count
        )
        document.job = Job(status="queued", stage="", done=0, total=0, attempts=0)
        session.add(document)
        temporary.replace(_pdf_path(settings, document))
        try:
            session.commit()
        except IntegrityError:  # dois envios do mesmo arquivo ao mesmo tempo
            session.rollback()
            response.status_code = 200
            return UploadOut(document=_out(_find_by_hash(session, sha256)), duplicate=True)
        worker.notify()
        return UploadOut(document=_out(document), duplicate=False)
    finally:
        temporary.unlink(missing_ok=True)


@router.get("/{document_id}", operation_id="getDocument")
def read_document(document: DocumentDep) -> DocumentOut:
    return _out(document)


@router.delete("/{document_id}", operation_id="deleteDocument", status_code=204)
def delete_document(document: DocumentDep, session: SessionDep, settings: SettingsDep) -> None:
    if document.job.status == "processing":
        raise HTTPException(409, "Espere a leitura terminar para excluir este edital.")
    path = _pdf_path(settings, document)
    session.delete(document)
    session.commit()
    path.unlink(missing_ok=True)


@router.post("/{document_id}/retry", operation_id="retryDocument")
def retry_document(document: DocumentDep, session: SessionDep, worker: WorkerDep) -> DocumentOut:
    job = document.job
    if job.status != "failed":
        raise HTTPException(409, "Só dá para repetir uma leitura que falhou.")
    job.status, job.stage, job.error, job.attempts = "queued", "", None, 0
    job.done = job.total = 0
    job.queued_at = now()
    session.commit()
    worker.notify()
    return _out(document)


@router.get("/{document_id}/reading", operation_id="getReading", response_model=Reading)
def get_reading(document: DocumentDep) -> Response:
    if document.reading is None:
        raise HTTPException(409, "A leitura deste edital ainda não terminou.")
    # O texto salvo já é o JSON validado; não precisa montar os objetos de novo.
    return Response(document.reading, media_type="application/json")


@router.get(
    "/{document_id}/pdf",
    operation_id="getPdf",
    response_class=FileResponse,
)
def get_pdf(document: DocumentDep, settings: SettingsDep) -> FileResponse:
    path = _pdf_path(settings, document)
    if not path.is_file():
        raise HTTPException(404, "O arquivo PDF não está mais na pasta de dados.")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=document.filename,
        content_disposition_type="inline",
    )
