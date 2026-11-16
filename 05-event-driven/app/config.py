"""Configuration loaded from environment variables or a .env file."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Event-Driven E-Commerce API"
    environment: str = "development"
    database_url: str = "sqlite:///./ecommerce.db"
    log_level: str = "INFO"

    # ``memory`` keeps the lab runnable with no external infrastructure. Set
    # BROKER_BACKEND=rabbitmq and run ``python -m app.worker`` for the real path.
    broker_backend: str = "memory"
    broker_url: str = "amqp://guest:guest@localhost:5672/%2F"
    broker_exchange: str = "ecommerce.events"
    broker_notification_queue: str = "ecommerce.notifications"
    broker_timeout_seconds: int = 5

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return one cached Settings instance per process."""
    return Settings()
