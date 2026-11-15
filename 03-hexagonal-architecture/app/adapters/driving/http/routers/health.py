"""Small health endpoint useful while running the lab locally.

How the core is reached is identical to every other router: through a port.
Here the probe is a driven port implemented by the database adapter.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.adapters.driving.http.deps import get_application
from app.composition import Application
from app.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health(application: Application = Depends(get_application)) -> dict[str, str]:
    application.health_probe.check()
    return {
        "status": "ok",
        "database": "ok",
        "environment": get_settings().environment,
    }
