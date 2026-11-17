"""Application factory for the API gateway."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from gateway.config import get_settings
from gateway.handlers import register_error_handlers
from gateway.routes import router
from gateway.upstream import GatewayClient, build_gateway_client


def create_app(*, upstream: GatewayClient | None = None) -> FastAPI:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    owns_upstream = upstream is None
    if upstream is None:
        upstream = build_gateway_client(
            customers_url=settings.customers_service_url,
            catalog_url=settings.catalog_service_url,
            ordering_url=settings.ordering_service_url,
            notifications_url=settings.notifications_service_url,
            timeout=settings.gateway_timeout_seconds,
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        if owns_upstream and upstream is not None:
            upstream.close()

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "API gateway for the microservices phase. It exposes the same "
            "nineteen operations as Phases 1-5 and forwards each request to the "
            "service that owns the data."
        ),
        lifespan=lifespan,
    )
    app.state.upstream = upstream
    register_error_handlers(app)
    app.include_router(router)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "gateway"}

    return app


app = create_app()
