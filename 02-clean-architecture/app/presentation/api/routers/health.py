"""Small health endpoint useful while running the lab locally."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.composition import Container
from app.config import get_settings
from app.presentation.api.deps import get_container

router = APIRouter(tags=["health"])


@router.get("/health")
def health(container: Container = Depends(get_container)) -> dict[str, str]:
    container.health_probe.check()
    return {
        "status": "ok",
        "database": "ok",
        "environment": get_settings().environment,
    }
