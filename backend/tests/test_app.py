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


def test_health_cria_o_banco(client, settings):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert settings.database_path.is_file()


def test_health_acusa_banco_indisponivel(client, settings, tmp_path):
    from app.db import create_db_engine

    client.app.state.engine = create_db_engine(tmp_path / "inexistente" / "x.db")
    response = client.get("/api/health")
    assert response.status_code == 503
    assert "banco" in response.json()["detail"]


def test_banco_usa_wal_e_chaves_estrangeiras(client):
    with client.app.state.engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_rota_de_api_desconhecida_nao_devolve_html(client, method):
    response = client.request(method, "/api/nao-existe")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"


@pytest.mark.parametrize("path", ["/", "/editais/42"])
def test_rotas_do_react_recebem_o_index(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert "Leitor" in response.text
    assert response.headers["cache-control"] == "no-cache"


def test_assets_tem_cache_longo_e_404_quando_faltam(client):
    assert "immutable" in client.get("/assets/app-abc.js").headers["cache-control"]
    assert client.get("/assets/antigo.js").status_code == 404


def test_nao_serve_arquivos_fora_da_pasta_estatica(client, settings):
    (settings.data_dir / "segredo.txt").write_text("segredo")
    response = client.get("/%2e%2e/data/segredo.txt")
    assert "segredo" not in response.text


def test_sobe_sem_frontend_compilado(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", static_dir=tmp_path / "nada")
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health").status_code == 200


def test_variavel_vazia_usa_o_padrao(monkeypatch):
    monkeypatch.setenv("DATA_DIR", "")
    assert str(Settings().data_dir) == "data"
