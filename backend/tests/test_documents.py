import os
import time

import pikepdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import create_db_engine
from app.main import create_app
from app.models import Base, Document, Job
from app.worker import Worker
from tests.pdfs import Edital


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", static_dir=tmp_path / "none", max_upload_mb=1)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def pdf(tmp_path):
    document = Edital()
    document.add_page()
    document.text_block("1 DAS REGRAS", bold=True)
    document.text_block("1.1 A taxa é de R$ 160,00.")
    return document.save(tmp_path / "edital.pdf")


def upload(client, content, name="edital.pdf"):
    return client.post("/api/documents", files={"file": (name, content, "application/pdf")})


def wait(client, document_id, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        document = client.get(f"/api/documents/{document_id}").json()
        if document["job"]["status"] in ("done", "failed"):
            return document
        time.sleep(0.05)
    raise AssertionError(f"job did not finish: {document}")


def test_upload_reads_pdf_and_serves_it(client, pdf):
    content = pdf.read_bytes()
    response = upload(client, content)
    assert response.status_code == 201
    document = response.json()["document"]
    assert document["filename"] == "edital.pdf"
    assert document["page_count"] == 1

    assert wait(client, document["id"])["job"]["status"] == "done"
    reading = client.get(f"/api/documents/{document['id']}/reading").json()
    assert [b["number"] for b in reading["blocks"]] == ["1", "1.1"]
    assert reading["filename"] == "edital.pdf"

    served = client.get(f"/api/documents/{document['id']}/pdf")
    assert served.content == content
    assert served.headers["content-type"] == "application/pdf"
    assert served.headers["content-disposition"].startswith("inline")
    partial = client.get(f"/api/documents/{document['id']}/pdf", headers={"Range": "bytes=0-3"})
    assert (partial.status_code, partial.content) == (206, b"%PDF")


def test_repeated_pdf_returns_existing_document(client, pdf):
    first = upload(client, pdf.read_bytes()).json()["document"]
    again = upload(client, pdf.read_bytes(), "other-name.pdf")
    assert again.status_code == 200
    assert again.json()["duplicate"] is True
    assert again.json()["document"]["id"] == first["id"]
    assert len(client.get("/api/documents").json()) == 1


def test_rejects_bad_files_and_leaves_nothing_behind(client, settings, pdf, tmp_path):
    with pikepdf.open(pdf) as document:
        document.save(tmp_path / "p.pdf", encryption=pikepdf.Encryption(user="x", owner="y"))
    cases = [
        (b"just text", 422, "não é um PDF"),
        (b"", 422, "não é um PDF"),
        (b"%PDF-1.7 junk", 422, "corrompido"),
        ((tmp_path / "p.pdf").read_bytes(), 422, "senha"),
        (b"%PDF-" + b"0" * 1024 * 1024, 413, "1 MB"),
    ]
    for content, status, message in cases:
        response = upload(client, content)
        assert response.status_code == status
        assert message in response.json()["detail"]
    assert client.get("/api/documents").json() == []
    assert list(settings.pdf_dir.iterdir()) == []


def test_filename_never_becomes_a_path(client, settings, pdf):
    document = upload(client, pdf.read_bytes(), "../../evil.pdf").json()["document"]
    assert document["filename"] == "evil.pdf"
    assert len(list(settings.pdf_dir.iterdir())) == 1


def test_delete_removes_record_and_file(client, settings, pdf):
    document_id = upload(client, pdf.read_bytes()).json()["document"]["id"]
    wait(client, document_id)
    assert client.delete(f"/api/documents/{document_id}").status_code == 204
    assert client.get(f"/api/documents/{document_id}").status_code == 404
    assert list(settings.pdf_dir.iterdir()) == []


def test_missing_document_and_unfinished_reading(client, settings):
    assert client.get("/api/documents/9/reading").status_code == 404
    document_id = add_document(client.app.state.engine, status="failed", attempts=1)
    assert client.get(f"/api/documents/{document_id}/reading").status_code == 409


def add_document(engine, **job):
    with Session(engine) as session:
        document = Document(filename="a.pdf", sha256="abc", size=1, page_count=1, job=Job(**job))
        session.add(document)
        session.commit()
        return document.id


def crash(path, filename, connection):
    connection.send(("progress", ("Lendo páginas", 1, 2)))
    os._exit(1)


def succeed(path, filename, connection):
    connection.send(("result", "{}"))


def hang(path, filename, connection):
    connection.send(("progress", ("Lendo páginas", 1, 2)))
    time.sleep(60)


@pytest.fixture
def engine(tmp_path):
    engine = create_db_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def run_until(engine, worker, document_id, condition):
    worker.start()
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            with Session(engine) as session:
                job = session.get(Document, document_id).job
                if condition(job):
                    session.expunge_all()
                    return job
            time.sleep(0.05)
        raise AssertionError("condition not reached")
    finally:
        worker.stop()


def test_crashed_reader_fails_the_job_but_not_the_server(engine, tmp_path):
    document_id = add_document(engine)
    worker = Worker(engine, tmp_path, target=crash)
    job = run_until(engine, worker, document_id, lambda j: j.status == "failed")
    assert "parou de repente" in job.error


def test_interrupted_job_resumes_after_restart(engine, tmp_path):
    document_id = add_document(engine)
    worker = Worker(engine, tmp_path, target=hang)
    job = run_until(engine, worker, document_id, lambda j: j.stage == "Lendo páginas")
    assert (job.status, job.attempts) == ("processing", 1)

    worker = Worker(engine, tmp_path, target=succeed)
    job = run_until(engine, worker, document_id, lambda j: j.status == "done")
    assert job.attempts == 2


def test_job_interrupted_twice_is_marked_as_failed(engine, tmp_path):
    document_id = add_document(engine, status="processing", attempts=2)
    worker = Worker(engine, tmp_path, target=succeed)
    job = run_until(engine, worker, document_id, lambda j: j.status == "failed")
    assert "interrompida" in job.error


def test_retry_only_after_failure(client, settings, pdf):
    document_id = upload(client, pdf.read_bytes()).json()["document"]["id"]
    wait(client, document_id)
    assert client.post(f"/api/documents/{document_id}/retry").status_code == 409
    with Session(client.app.state.engine) as session:
        session.get(Document, document_id).job.status = "failed"
        session.commit()
    assert client.post(f"/api/documents/{document_id}/retry").status_code == 200
    assert wait(client, document_id)["job"]["status"] == "done"
