"""Application factory for the payments microservice."""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from payment_service.clock import Clock, SystemClock
from payment_service.config import get_settings
from payment_service.database import build_engine
from payment_service.handlers import register_error_handlers
from payment_service.router import router
from payment_service.schema import create_schema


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
            "Payments microservice. Owns payment records and simulates a "
            "provider. Internal endpoints are called only by the ordering service."
        ),
        lifespan=lifespan,
    )
    app.state.session_factory = session_factory
    app.state.clock = clock or SystemClock()
    register_error_handlers(app)
    app.include_router(router)

    @app.get("/health", tags=["health"])
    def health(request: Request) -> dict[str, str]:
        factory: Callable[[], Session] = request.app.state.session_factory
        with factory() as session:
            session.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "database": "ok",
            "service": "payments",
            "environment": settings.environment,
        }

    return app


app = create_app()
