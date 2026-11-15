"""Application factory.

Tests call ``create_app(init_database=False)`` and override ``get_db`` so they
never touch the real SQLite file.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.api.errors import register_error_handlers
from app.api.routers import carts, customers, health, notifications, orders, products
from app.config import get_settings
from app.database import init_db


def create_app(*, init_database: bool = True) -> FastAPI:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if init_database:
            init_db()
        yield

    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Educational layered e-commerce API: routers -> services -> "
            "repositories -> ORM models."
        ),
        lifespan=lifespan,
    )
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
