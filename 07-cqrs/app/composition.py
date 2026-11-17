"""Composition root for the CQRS application.

Two databases, two models, one deployable. This module is the only place that
constructs repositories and handlers, and it is where the transaction boundary
lives:

* a command scope commits the write database, then runs the projector;
* a query scope opens the read database and never commits anything.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.clock import SystemClock
from app.adapters.health import DatabaseHealthProbe
from app.adapters.payments import SimulatedPaymentGateway
from app.config import Settings
from app.projections import Projector, rebuild_read_model
from app.read.queries import QueryHandlers
from app.schema import create_schemas, drop_schemas
from app.shared.clock import Clock
from app.shared.database import build_engine
from app.shared.errors import ProjectionError
from app.shared.health import HealthProbe
from app.write.commands import CommandHandlers
from app.write.payments import PaymentGateway
from app.write.repositories import (
    CartRepository,
    CustomerRepository,
    NotificationRepository,
    OrderRepository,
    PaymentRepository,
    ProductRepository,
)


@dataclass(slots=True)
class CommandScope:
    """One write transaction plus the projections that follow it."""

    session: Session
    commands: CommandHandlers
    projector: Projector
    projections_enabled: bool

    def commit_and_project(self) -> None:
        """Commit the write model, then update the read model.

        If projection fails, the write is already durable. The API returns an
        error and the read model stays stale until a retry or a rebuild. That
        is the dual-write problem in one method.
        """
        self.session.commit()
        events = self.commands.take_events()
        if self.projections_enabled and events:
            try:
                self.projector.apply(events)
            except Exception as exc:
                # The write is already durable. Do not pretend the command
                # failed: report that the derived read model is stale and let
                # the caller retry the read or run `python -m app.rebuild`.
                raise ProjectionError(
                    "Write committed but the read model could not be updated",
                    details={
                        "reason": "projection_failed",
                        "events": len(events),
                        "error": str(exc),
                    },
                ) from exc

    def rollback(self) -> None:
        self.session.rollback()
        self.commands.take_events()

    def close(self) -> None:
        self.session.close()


@dataclass(slots=True)
class QueryScope:
    """One read-only session against the read database."""

    session: Session
    queries: QueryHandlers

    def close(self) -> None:
        self.session.close()


@dataclass(frozen=True, slots=True)
class Application:
    """Process-wide wiring. A scope is created per request."""

    _write_session_factory: Callable[[], Session]
    _read_session_factory: Callable[[], Session]
    _projector: Projector
    clock: Clock
    gateway: PaymentGateway
    health_probe: HealthProbe
    projections_enabled: bool
    initialize: Callable[[], None]
    drop: Callable[[], None]
    rebuild_read_model: Callable[[], int]

    def commands(self) -> CommandScope:
        session = self._write_session_factory()
        commands = CommandHandlers(
            session=session,
            customers=CustomerRepository(session),
            products=ProductRepository(session),
            carts=CartRepository(session),
            orders=OrderRepository(session),
            payments=PaymentRepository(session),
            notifications=NotificationRepository(session),
            gateway=self.gateway,
            clock=self.clock,
        )
        return CommandScope(
            session=session,
            commands=commands,
            projector=self._projector,
            projections_enabled=self.projections_enabled,
        )

    def queries(self) -> QueryScope:
        session = self._read_session_factory()
        return QueryScope(session=session, queries=QueryHandlers(session))


def build_application(
    settings: Settings,
    *,
    write_engine: Engine | None = None,
    read_engine: Engine | None = None,
    write_session_factory: sessionmaker[Session] | None = None,
    read_session_factory: sessionmaker[Session] | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
    projector: Projector | None = None,
    health_probe: HealthProbe | None = None,
    projections_enabled: bool | None = None,
) -> Application:
    """Wire both sides.

    Tests pass two in-memory engines and deterministic ports; production passes
    nothing and gets the two configured SQLite files.
    """
    write_engine = write_engine or build_engine(settings.write_database_url)
    read_engine = read_engine or build_engine(settings.read_database_url)

    write_factory = write_session_factory or sessionmaker(
        bind=write_engine, autoflush=False, expire_on_commit=False
    )
    read_factory = read_session_factory or sessionmaker(
        bind=read_engine, autoflush=False, expire_on_commit=False
    )

    projector = projector or Projector(write_factory, read_factory)
    enabled = (
        settings.projections_enabled
        if projections_enabled is None
        else projections_enabled
    )

    return Application(
        _write_session_factory=write_factory,
        _read_session_factory=read_factory,
        _projector=projector,
        clock=clock or SystemClock(),
        gateway=gateway or SimulatedPaymentGateway(),
        health_probe=health_probe
        or DatabaseHealthProbe(write_factory, read_factory),
        projections_enabled=enabled,
        initialize=lambda: create_schemas(write_engine, read_engine),
        drop=lambda: drop_schemas(write_engine, read_engine),
        rebuild_read_model=lambda: rebuild_read_model(
            write_session_factory=write_factory,
            read_session_factory=read_factory,
            read_engine=read_engine,
        ),
    )
