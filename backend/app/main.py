import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.db import create_db_engine

VERSION = "0.1.0"

router = APIRouter(prefix="/api")


class Health(BaseModel):
    status: Literal["ok"]
    version: str


@router.get("/health", operation_id="getHealth")
def get_health(request: Request) -> Health:
    """Confirma que o banco responde e que a pasta de dados aceita gravação."""
    try:
        with request.app.state.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        raise HTTPException(503, "O banco de dados não respondeu.") from error
    if not os.access(request.app.state.settings.data_dir, os.W_OK):
        raise HTTPException(503, "A pasta de dados não permite gravação.")
    return Health(status="ok", version=VERSION)


@router.api_route(
    "/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
def api_not_found(path: str):
    raise HTTPException(404, "Rota não encontrada.")


def _add_frontend(app: FastAPI, static_dir: Path) -> None:
    root = static_dir.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        file = (root / path).resolve()
        if file.is_relative_to(root) and file.is_file():
            # O Vite põe um hash no nome de tudo que gera em assets/.
            immutable = path.startswith("assets/")
            cache = "public, max-age=31536000, immutable" if immutable else "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        if path.startswith("assets/"):
            raise HTTPException(404, "Arquivo não encontrado.")
        # Demais caminhos são rotas do React.
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        app.state.settings = settings
        app.state.engine = create_db_engine(settings.database_path)
        yield
        app.state.engine.dispose()

    app = FastAPI(
        title="Leitor de Editais",
        version=VERSION,
        lifespan=lifespan,
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
    )
    app.include_router(router)
    # No desenvolvimento quem serve a interface é o Vite.
    if (settings.static_dir / "index.html").is_file():
        _add_frontend(app, settings.static_dir)
    return app
