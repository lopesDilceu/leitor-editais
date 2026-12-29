import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<title>Leitor</title>")
    (static / "assets" / "app-abc.js").write_text("ok")
    return Settings(data_dir=tmp_path / "data", static_dir=static)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        yield client


def test_health_creates_database(client, settings):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert settings.database_path.is_file()


def test_health_reports_unavailable_database(client, settings, tmp_path):
    from app.db import create_db_engine

    client.app.state.engine = create_db_engine(tmp_path / "missing" / "x.db")
    response = client.get("/api/health")
    assert response.status_code == 503
    assert "banco" in response.json()["detail"]


def test_database_uses_wal_and_foreign_keys(client):
    with client.app.state.engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_unknown_api_route_does_not_return_html(client, method):
    response = client.request(method, "/api/missing")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"


@pytest.mark.parametrize("path", ["/", "/editais/42"])
def test_react_routes_get_index(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert "Leitor" in response.text
    assert response.headers["cache-control"] == "no-cache"


def test_assets_are_cached_and_404_when_missing(client):
    assert "immutable" in client.get("/assets/app-abc.js").headers["cache-control"]
    assert client.get("/assets/old.js").status_code == 404


def test_does_not_serve_files_outside_static_dir(client, settings):
    (settings.data_dir / "secret.txt").write_text("secret")
    response = client.get("/%2e%2e/data/secret.txt")
    assert "secret" not in response.text


def test_starts_without_built_frontend(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", static_dir=tmp_path / "nothing")
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health").status_code == 200


def test_empty_variable_uses_default(monkeypatch):
    monkeypatch.setenv("DATA_DIR", "")
    assert str(Settings().data_dir) == "data"
