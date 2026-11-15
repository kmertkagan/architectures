"""Application factory.

Tests build a container around an in-memory SQLite engine and call
``create_app(container=container, init_database_on_startup=False)``, so they
never touch the real database file.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.composition import Container, build_container, init_database
from app.config import get_settings
from app.presentation.api.errors import register_error_handlers
from app.presentation.api.routers import (
    carts,
    customers,
    health,
    notifications,
    orders,
    products,
)


def create_app(
    *,
    container: Container | None = None,
    init_database_on_startup: bool = True,
) -> FastAPI:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    container = container or build_container(settings)
    app_container = container

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if init_database_on_startup:
            init_database(app_container)
        yield

    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Educational clean-architecture e-commerce API: presentation -> "
            "application use cases -> domain, with SQLAlchemy adapters at the edge."
        ),
        lifespan=lifespan,
    )
    application.state.container = container
    register_error_handlers(application)

    api = APIRouter(prefix="/api/v1")
    api.include_router(customers.router)
    api.include_router(products.router)
    api.include_router(carts.router)
    api.include_router(orders.router)
    api.include_router(notifications.router)

    application.include_router(api)
    application.include_router(health.router)
    return application


app = create_app()
