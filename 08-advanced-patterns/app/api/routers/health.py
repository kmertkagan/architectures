"""Small health endpoint useful while running the lab locally."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.dependencies import get_application
from app.composition import Application
from app.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health(application: Application = Depends(get_application)) -> dict[str, str]:
    application.health_probe.check()
    return {
        "status": "ok",
        "database": "ok",
        "cache": application.settings.cache_backend,
        "outbox_relay": application.settings.outbox_relay_mode,
        "environment": get_settings().environment,
    }
