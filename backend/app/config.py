from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Variável presente mas vazia no .env vale como ausente.
    model_config = SettingsConfigDict(env_ignore_empty=True)

    data_dir: Path = Path("data")
    static_dir: Path = Path("static")

    @property
    def database_path(self) -> Path:
        return self.data_dir / "leitor.db"
