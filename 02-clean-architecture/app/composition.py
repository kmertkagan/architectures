"""Composition root.

The only place where concrete adapters meet the application. ``main`` builds a
container once per process; tests build one around an in-memory database.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.application.ports import (
    Clock,
    HealthProbe,
    NotificationSender,
    PaymentGateway,
)
from app.config import Settings
from app.infrastructure.clock import SystemClock
from app.infrastructure.database import build_engine, init_db
from app.infrastructure.health import DatabaseHealthProbe
from app.infrastructure.notifications import SimulatedEmailSender
from app.infrastructure.payments import SimulatedPaymentGateway
from app.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork


@dataclass(frozen=True, slots=True)
class Container:
    engine: Engine
    session_factory: sessionmaker[Session]
    gateway: PaymentGateway
    notification_sender: NotificationSender
    clock: Clock
    health_probe: HealthProbe

    def unit_of_work(self) -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(self.session_factory())


def build_container(
    settings: Settings,
    *,
    engine: Engine | None = None,
    session_factory: sessionmaker[Session] | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
) -> Container:
    engine = engine or build_engine(settings.database_url)
    factory = session_factory or sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    clock = clock or SystemClock()
    return Container(
        engine=engine,
        session_factory=factory,
        gateway=gateway or SimulatedPaymentGateway(),
        notification_sender=SimulatedEmailSender(clock),
        clock=clock,
        health_probe=DatabaseHealthProbe(factory),
    )


def init_database(container: Container) -> None:
    init_db(container.engine)
