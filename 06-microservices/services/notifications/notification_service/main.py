"""Application factory for the notifications microservice."""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from notification_service.clock import Clock, SystemClock
from notification_service.config import get_settings
from notification_service.database import build_engine
from notification_service.handlers import register_error_handlers
from notification_service.router import internal_router, public_router
from notification_service.schema import create_schema


def create_app(
    *,
    session_factory: sessionmaker[Session] | None = None,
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

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if init_database_on_startup and engine is not None:
            create_schema(engine)
        yield
        if engine is not None:
            engine.dispose()

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Notifications microservice. Owns the notification log and composes "
            "simulated e-mails. Internal endpoints are called by the ordering "
            "service after its order transaction commits."
        ),
        lifespan=lifespan,
    )
    app.state.session_factory = session_factory
    app.state.clock = clock or SystemClock()
    register_error_handlers(app)
    app.include_router(public_router)
    app.include_router(internal_router)

    @app.get("/health", tags=["health"])
    def health(request: Request) -> dict[str, str]:
        factory: Callable[[], Session] = request.app.state.session_factory
        with factory() as session:
            session.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "database": "ok",
            "service": "notifications",
            "environment": settings.environment,
        }

    return app


app = create_app()
