"""Application factory for the ordering microservice."""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from ordering_service.clock import Clock, SystemClock
from ordering_service.config import get_settings
from ordering_service.database import build_engine
from ordering_service.handlers import register_error_handlers
from ordering_service.http_clients import build_remotes
from ordering_service.remotes import Remotes
from ordering_service.routers import cart, orders
from ordering_service.schema import create_schema


def create_app(
    *,
    session_factory: sessionmaker[Session] | None = None,
    remotes: Remotes | None = None,
    clock: Clock | None = None,
    init_database_on_startup: bool = True,
) -> FastAPI:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    engine = None
    if session_factory is None:
        engine = build_engine(settings.database_url)
        session_factory = sessionmaker(
            bind=engine, autoflush=False, expire_on_commit=False
        )

    owns_remotes = remotes is None
    if remotes is None:
        customers, catalog, payments, notifications = build_remotes(
            customers_url=settings.customers_url,
            catalog_url=settings.catalog_url,
            payments_url=settings.payments_url,
            notifications_url=settings.notifications_url,
            timeout=settings.remote_timeout_seconds,
        )
        remotes = Remotes(
            customers=customers,
            catalog=catalog,
            payments=payments,
            notifications=notifications,
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if init_database_on_startup and engine is not None:
            create_schema(engine)
        yield
        if owns_remotes and remotes is not None:
            remotes.close()
        if engine is not None:
            engine.dispose()

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Ordering microservice. Owns carts and orders and orchestrates "
            "customers, catalog, payments and notifications over HTTP. There is "
            "no distributed transaction; failures are compensated explicitly."
        ),
        lifespan=lifespan,
    )
    app.state.session_factory = session_factory
    app.state.clock = clock or SystemClock()
    app.state.remotes = remotes
    register_error_handlers(app)
    app.include_router(cart.router)
    app.include_router(orders.router)

    @app.get("/health", tags=["health"])
    def health(request: Request) -> dict[str, str]:
        factory: Callable[[], Session] = request.app.state.session_factory
        with factory() as session:
            session.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "database": "ok",
            "service": "ordering",
            "environment": settings.environment,
        }

    return app


app = create_app()
