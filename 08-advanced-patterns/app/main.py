"""Application factory for the HTTP edge.

Tests build an ``Application`` around an in-memory SQLite engine and call
``create_app(application=..., init_database_on_startup=False)``, so they never
touch the real database file, RabbitMQ or Redis.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.openapi.utils import get_openapi

from app.api.errors import register_error_handlers
from app.api.routers import (
    carts,
    customers,
    health,
    notifications,
    orders,
    products,
)
from app.composition import Application, build_application
from app.config import get_settings
from app.infrastructure import AdvancedPatternsMiddleware


def _with_idempotency_header(app: FastAPI) -> None:
    """Document the optional Idempotency-Key header on mutating operations.

    The middleware enforces the behaviour; this only makes the contract visible
    in /openapi.json so a client can discover it. GET and /health are untouched.
    """

    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        header = {
            "name": "Idempotency-Key",
            "in": "header",
            "required": False,
            "description": (
                "Replaying the same key with the same method, path and body "
                "returns the original response instead of repeating the mutation."
            ),
            "schema": {"type": "string", "minLength": 1, "maxLength": 200},
        }
        for path_item in schema.get("paths", {}).values():
            for method, operation in path_item.items():
                if isinstance(operation, dict) and method.lower() in {
                    "post",
                    "patch",
                    "put",
                    "delete",
                }:
                    operation.setdefault("parameters", []).append(dict(header))
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]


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
            "Educational advanced-patterns e-commerce API: an event-driven "
            "monolith hardened with a transactional outbox, a durable checkout "
            "saga, request idempotency and cache-aside Redis caching. Memory "
            "adapters keep the default run infrastructure-free."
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

    _with_idempotency_header(http_app)
    http_app.add_middleware(AdvancedPatternsMiddleware, application=core)
    return http_app


app = create_app()
