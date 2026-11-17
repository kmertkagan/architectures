"""Configuration for the API gateway.

The gateway knows only where the services are. It has no business rules and no
database; that is what makes it replaceable and keeps the public API stable
while the services behind it evolve.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "API Gateway"
    environment: str = "development"
    customers_service_url: str = "http://127.0.0.1:8001"
    catalog_service_url: str = "http://127.0.0.1:8002"
    ordering_service_url: str = "http://127.0.0.1:8003"
    notifications_service_url: str = "http://127.0.0.1:8005"
    gateway_timeout_seconds: float = 5.0
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
