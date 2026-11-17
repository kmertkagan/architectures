"""Configuration loaded from environment variables or a .env file.

Phase 7 has **two** databases. The names are explicit so nobody accidentally
points both sides at the same file and hides a projection bug.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "CQRS E-Commerce API"
    environment: str = "development"
    write_database_url: str = "sqlite:///./data/cqrs-write.db"
    read_database_url: str = "sqlite:///./data/cqrs-read.db"
    projections_enabled: bool = Field(
        default=True,
        description=(
            "Run the read-model projector after every committed command. "
            "Disable it to observe the stale-read window; rebuild the read "
            "model afterwards with 'python -m app.rebuild'."
        ),
    )
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return one cached Settings instance per process."""
    return Settings()
