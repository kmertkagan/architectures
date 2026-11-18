"""Configuration loaded from environment variables or a .env file.

Phase 8 adds three operational knobs to the event-driven baseline: a cache
backend, an outbox relay mode and a saga pause point for crash simulations.
Every default keeps the lab runnable with no external infrastructure.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Advanced Patterns E-Commerce API"
    environment: str = "development"
    database_url: str = "sqlite:///./data/advanced.db"
    log_level: str = "INFO"

    # ``memory`` keeps the lab runnable with no external infrastructure. Set
    # BROKER_BACKEND=rabbitmq and run ``python -m app.worker`` for the real path.
    broker_backend: str = "memory"
    broker_url: str = "amqp://guest:guest@localhost:5672/%2F"
    broker_exchange: str = "ecommerce.events"
    broker_notification_queue: str = "ecommerce.notifications"
    broker_timeout_seconds: int = 5

    # Redis is used only as a cache. The memory adapter is the offline default.
    cache_backend: str = "memory"
    redis_url: str = "redis://localhost:6379/0"
    cache_enabled: bool = True
    cache_ttl_seconds: int = 30

    # ``sync`` drains the outbox after each HTTP commit. ``worker`` leaves the
    # rows for `python -m app.relay`, making the delivery gap observable.
    outbox_relay_mode: str = "sync"
    outbox_batch_size: int = 50

    # Test-only crash injection. After a committed saga step whose name matches
    # this value, the request raises SagaPaused and leaves recovery to the CLI.
    saga_pause_after: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return one cached Settings instance per process."""
    return Settings()
