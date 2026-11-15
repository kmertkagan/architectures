"""Composition root: one process, one transaction, four modules.

This is the only place that knows how the modules are constructed. The API edge
receives contracts, never services, repositories or models.

The request-scoped ``AppScope`` is the modular monolith's superpower: all four
modules share one SQLAlchemy session, so a checkout can write an order, reserve
stock through the catalog contract and record a notification in one ACID
transaction. Phase 6 gives that guarantee up when the modules become services.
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
from app.modules.catalog.contract import Catalog
from app.modules.catalog.repository import ProductRepository
from app.modules.catalog.service import ProductService
from app.modules.customers.contract import Customers
from app.modules.customers.repository import CustomerRepository
from app.modules.customers.service import CustomerService
from app.modules.notifications.contract import Notifications
from app.modules.notifications.repository import NotificationRepository
from app.modules.notifications.service import NotificationService
from app.modules.ordering.contract import Ordering
from app.modules.ordering.payments import PaymentGateway
from app.modules.ordering.repository import (
    CartRepository,
    OrderRepository,
    PaymentRepository,
)
from app.modules.ordering.service import OrderingService
from app.schema import create_schema, drop_schema
from app.shared.clock import Clock
from app.shared.database import build_engine
from app.shared.health import HealthProbe


@dataclass(slots=True)
class AppScope:
    """One request: one session, one transaction, every module wired to it."""

    session: Session
    customers: Customers
    catalog: Catalog
    notifications: Notifications
    ordering: Ordering

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()

    def close(self) -> None:
        """Closing an uncommitted session rolls it back, then releases it."""
        self.session.close()


@dataclass(frozen=True, slots=True)
class Application:
    """The process-wide wiring. A scope is created per request."""

    _session_factory: Callable[[], Session]
    clock: Clock
    gateway: PaymentGateway
    health_probe: HealthProbe
    initialize: Callable[[], None]
    drop: Callable[[], None]

    def scope(self) -> AppScope:
        session = self._session_factory()
        customers = CustomerService(CustomerRepository(session), self.clock)
        catalog = ProductService(ProductRepository(session), self.clock)
        notifications = NotificationService(
            NotificationRepository(session), self.clock
        )
        ordering = OrderingService(
            carts=CartRepository(session),
            orders=OrderRepository(session),
            payments=PaymentRepository(session),
            customers=customers,
            catalog=catalog,
            notifications=notifications,
            gateway=self.gateway,
            clock=self.clock,
        )
        return AppScope(
            session=session,
            customers=customers,
            catalog=catalog,
            notifications=notifications,
            ordering=ordering,
        )


def build_application(
    settings: Settings,
    *,
    engine: Engine | None = None,
    session_factory: sessionmaker[Session] | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
    health_probe: HealthProbe | None = None,
) -> Application:
    """Wire every module and return the application behind module contracts.

    Tests pass an in-memory engine and a deterministic gateway; production
    passes nothing and gets the configured SQLite database and simulation.
    """
    engine = engine or build_engine(settings.database_url)
    factory = session_factory or sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    clock = clock or SystemClock()
    return Application(
        _session_factory=factory,
        clock=clock,
        gateway=gateway or SimulatedPaymentGateway(),
        health_probe=health_probe or DatabaseHealthProbe(factory),
        initialize=lambda: create_schema(engine),
        drop=lambda: drop_schema(engine),
    )
