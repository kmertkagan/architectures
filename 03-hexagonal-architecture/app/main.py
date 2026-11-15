"""Application factory for the HTTP driving adapter.

Tests build an ``Application`` around an in-memory SQLite engine and call
``create_app(application=..., init_database_on_startup=False)``, so they never
touch the real database file.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.adapters.driving.http.errors import register_error_handlers
from app.adapters.driving.http.routers import (
    carts,
    customers,
    health,
    notifications,
    orders,
    products,
)
from app.composition import Application, build_application
from app.config import get_settings


def create_app(
    *,
    application: Application | None = None,
    init_database_on_startup: bool = True,
) -> FastAPI:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    core = application or build_application(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if init_database_on_startup:
            core.initialize()
        yield

    http_app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Educational hexagonal e-commerce API: driving adapters (HTTP, CLI) "
            "call core input ports; core output ports are implemented by driven "
            "adapters such as SQLAlchemy."
        ),
        lifespan=lifespan,
    )
    http_app.state.application = core
    register_error_handlers(http_app)

    api = APIRouter(prefix="/api/v1")
    api.include_router(customers.router)
    api.include_router(products.router)
    api.include_router(carts.router)
    api.include_router(orders.router)
    api.include_router(notifications.router)

    http_app.include_router(api)
    http_app.include_router(health.router)
    return http_app


app = create_app()
