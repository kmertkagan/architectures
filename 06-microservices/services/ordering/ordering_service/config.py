"""Configuration for the ordering service.

The ordering service is the only service that calls four peers. Every URL is a
deployment decision, not a code dependency: a different environment can point
the same image at different addresses.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_DATA_DIR = Path(__file__).resolve().parents[3] / "data"


class Settings(BaseSettings):
    app_name: str = "Ordering Service"
    environment: str = "development"
    database_url: str = f"sqlite:///{(_DATA_DIR / 'ordering.db').as_posix()}"
    customers_url: str = "http://127.0.0.1:8001"
    catalog_url: str = "http://127.0.0.1:8002"
    payments_url: str = "http://127.0.0.1:8004"
    notifications_url: str = "http://127.0.0.1:8005"
    remote_timeout_seconds: float = 5.0
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
