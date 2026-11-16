"""Composition root: one process, four modules and an event bus.

This is the only place that knows how the modules are constructed. The API edge
receives contracts, never services, repositories or models.

The request-scoped ``AppScope`` still shares one SQLAlchemy session across the
four modules, so checkout writes the order and reserves stock atomically. What
changed in Phase 5 is the notification: it is no longer part of that transaction.
The ordering service appends an integration event to the scope's collector, and
``AppScope.commit`` publishes it only after the database commit succeeds.

With the default memory backend the consumer runs synchronously right after the
commit. With RabbitMQ the event travels through a broker to ``app.worker``, which
opens its own session and writes the notification later. Both paths demonstrate
the same architectural fact: the notification is now eventually consistent.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.clock import SystemClock
from app.adapters.health import DatabaseHealthProbe
from app.adapters.notification_events import NotificationEventConsumer
from app.adapters.payments import SimulatedPaymentGateway
from app.config import Settings
from app.messaging.broker import EventPublishError, EventPublisher
from app.messaging.events import (
    EventCollector,
    IntegrationEvent,
    OrderCancelled,
    OrderPlaced,
)
from app.messaging.memory import InMemoryEventBus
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
    """One request: one database transaction plus a post-commit event batch."""

    session: Session
    customers: Customers
    catalog: Catalog
    notifications: Notifications
    ordering: Ordering
    events: EventCollector
    publisher: EventPublisher

    def commit(self) -> None:
        """Commit the database first, then publish what the request recorded.

        Publishing after the commit is the important ordering. A rollback must
        never leave a consumer reacting to an order that does not exist. The
        reverse failure is possible and deliberate: if the broker is down, the
        order is durable but the event is lost. Phase 8's outbox removes it.
        """

        self.session.commit()
        pending = self.events.drain()
        for event in pending:
            try:
                self.publisher.publish(event)
            except EventPublishError:
                raise
            except Exception as exc:  # pragma: no cover - adapter-specific
                raise EventPublishError(
                    f"Failed to publish {event.event_type} for order "
                    f"{event.order_id}"
                ) from exc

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
    publisher: EventPublisher
    initialize: Callable[[], None]
    drop: Callable[[], None]

    def new_session(self) -> Session:
        """Open a fresh session, used by consumers and out-of-request work."""
        return self._session_factory()

    def scope(self) -> AppScope:
        session = self._session_factory()
        events = EventCollector()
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
            events=events,
            gateway=self.gateway,
            clock=self.clock,
        )
        return AppScope(
            session=session,
            customers=customers,
            catalog=catalog,
            notifications=notifications,
            ordering=ordering,
            events=events,
            publisher=self.publisher,
        )


def _create_publisher(settings: Settings) -> EventPublisher:
    if settings.broker_backend.lower() == "rabbitmq":
        # Imported lazily so the memory backend works even when pika is absent.
        from app.messaging.rabbitmq import RabbitMQEventBus

        return RabbitMQEventBus(settings)
    return InMemoryEventBus()


def build_application(
    settings: Settings,
    *,
    engine: Engine | None = None,
    session_factory: sessionmaker[Session] | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
    health_probe: HealthProbe | None = None,
    publisher: EventPublisher | None = None,
) -> Application:
    """Wire every module and return the application behind module contracts.

    Tests pass an in-memory engine, a deterministic gateway and (optionally) a
    publisher. Production passes nothing and gets the configured SQLite
    database plus the backend selected by ``BROKER_BACKEND``.
    """

    engine = engine or build_engine(settings.database_url)
    factory = session_factory or sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    clock = clock or SystemClock()
    bus = publisher or _create_publisher(settings)

    if isinstance(bus, InMemoryEventBus):
        consumer = NotificationEventConsumer(factory, clock)
        bus.subscribe(OrderPlaced, consumer)
        bus.subscribe(OrderCancelled, consumer)

    return Application(
        _session_factory=factory,
        clock=clock,
        gateway=gateway or SimulatedPaymentGateway(),
        health_probe=health_probe or DatabaseHealthProbe(factory),
        publisher=bus,
        initialize=lambda: create_schema(engine),
        drop=lambda: drop_schema(engine),
    )


__all__ = [
    "AppScope",
    "Application",
    "EventCollector",
    "IntegrationEvent",
    "build_application",
]
