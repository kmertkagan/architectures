"""Configuration for the customers service.

Every service has its own settings class and its own database URL. Nothing here
is shared with another service at runtime: the duplication is what makes the
service independently deployable.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_DATA_DIR = Path(__file__).resolve().parents[3] / "data"


class Settings(BaseSettings):
    app_name: str = "Customers Service"
    environment: str = "development"
    database_url: str = f"sqlite:///{(_DATA_DIR / 'customers.db').as_posix()}"
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
