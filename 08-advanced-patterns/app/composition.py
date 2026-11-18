"""Composition root: modules, a durable outbox, a saga and HTTP infrastructure.

The API edge only ever sees module contracts. This module is the single place
that knows about transactions, the outbox relay, the saga orchestrator and the
cache/idempotency adapters:

* a business transaction writes its integration events into ``outbox_messages``
  **before** committing, so state and facts agree even if the broker is down;
* checkout is routed to ``CheckoutSaga``, whose own committed steps use the same
  outbox hook;
* the relay publishes committed rows after the request commits (``sync`` mode)
  or later from ``python -m app.relay`` (``worker`` mode);
* the middleware caches safe GETs and replays keyed mutations. Memory adapters
  keep every default run infrastructure-free.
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
from app.cache.memory import InMemoryCache
from app.cache.ports import Cache, NullCache
from app.cache.redis_cache import RedisCache
from app.config import Settings
from app.idempotency.store import IdempotencyStore
from app.messaging.broker import EventPublisher
from app.messaging.events import EventCollector, OrderCancelled, OrderPlaced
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
from app.outbox.repository import OutboxRepository
from app.outbox.relay import OutboxRelay
from app.saga.orchestrator import CheckoutSaga
from app.saga.ordering import SagaOrdering
from app.saga.repository import SagaRepository
from app.schema import create_schema, drop_schema
from app.shared.clock import Clock
from app.shared.database import build_engine
from app.shared.health import HealthProbe


class ApplicationRelay:
    """Open a fresh session for each drain so retries never reuse stale state."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        publisher: EventPublisher,
        clock: Clock,
    ) -> None:
        self._session_factory = session_factory
        self._publisher = publisher
        self._clock = clock

    def publish_pending(self, limit: int = 50) -> int:
        with self._session_factory() as session:
            return OutboxRelay(
                OutboxRepository(session), self._publisher, self._clock
            ).publish_pending(limit=limit)


@dataclass(slots=True)
class AppScope:
    """One request: one transaction, one event collector, one outbox writer."""

    session: Session
    customers: Customers
    catalog: Catalog
    notifications: Notifications
    ordering: Ordering
    events: EventCollector
    publisher: EventPublisher
    outbox: OutboxRepository
    relay: ApplicationRelay
    clock: Clock
    settings: Settings

    def flush_events_to_outbox(self) -> None:
        """Stage collected events in the *current* transaction.

        Draining matters: a saga step may already have written its event to the
        outbox, and a later ``commit`` must not write a duplicate row.
        """

        for event in self.events.drain():
            self.outbox.add(event, self.clock.now())

    def commit(self) -> None:
        """Commit business data and outbox rows together, then deliver.

        Event publication is intentionally outside the transaction. Once the
        row is durable, delivery can fail and be retried without losing the
        fact; in ``sync`` mode the relay runs immediately, in ``worker`` mode a
        separate CLI does it later.
        """

        self.flush_events_to_outbox()
        self.session.commit()
        if self.settings.outbox_relay_mode.lower() == "sync":
            self.relay.publish_pending(limit=self.settings.outbox_batch_size)

    def rollback(self) -> None:
        self.session.rollback()

    def close(self) -> None:
        """Closing an uncommitted session rolls it back, then releases it."""
        self.session.close()


@dataclass(slots=True)
class Application:
    """The process-wide wiring. A scope is created per request."""

    _session_factory: Callable[[], Session]
    clock: Clock
    gateway: PaymentGateway
    health_probe: HealthProbe
    publisher: EventPublisher
    initialize: Callable[[], None]
    drop: Callable[[], None]
    settings: Settings
    cache: Cache
    cache_enabled: bool
    cache_ttl_seconds: int
    idempotency_store: IdempotencyStore
    relay: ApplicationRelay

    def new_session(self) -> Session:
        """Open a fresh session, used by consumers and out-of-request work."""
        return self._session_factory()

    def _make_saga(
        self,
        session: Session,
        events: EventCollector,
        on_commit: Callable[[], None],
    ) -> CheckoutSaga:
        """Build the workflow with request-scoped repositories and contracts."""

        return CheckoutSaga(
            session=session,
            sagas=SagaRepository(session),
            customers=CustomerService(CustomerRepository(session), self.clock),
            catalog=ProductService(ProductRepository(session), self.clock),
            carts=CartRepository(session),
            orders=OrderRepository(session),
            payments=PaymentRepository(session),
            events=events,
            gateway=self.gateway,
            clock=self.clock,
            pause_after=self.settings.saga_pause_after,
            on_commit=on_commit,
        )

    def scope(self) -> AppScope:
        session = self._session_factory()
        events = EventCollector()
        customers = CustomerService(CustomerRepository(session), self.clock)
        catalog = ProductService(ProductRepository(session), self.clock)
        notifications = NotificationService(
            NotificationRepository(session), self.clock
        )
        carts = CartRepository(session)
        orders = OrderRepository(session)
        payments = PaymentRepository(session)
        ordering = OrderingService(
            carts=carts,
            orders=orders,
            payments=payments,
            customers=customers,
            catalog=catalog,
            events=events,
            gateway=self.gateway,
            clock=self.clock,
        )
        scope = AppScope(
            session=session,
            customers=customers,
            catalog=catalog,
            notifications=notifications,
            ordering=ordering,
            events=events,
            publisher=self.publisher,
            outbox=OutboxRepository(session),
            relay=self.relay,
            clock=self.clock,
            settings=self.settings,
        )
        # Checkout is the one operation promoted to an application workflow.
        # Everything else stays in the ordering module, behind the same port.
        scope.ordering = SagaOrdering(
            ordering, self._make_saga(session, events, scope.flush_events_to_outbox)
        )
        return scope

    def recover_sagas(self) -> int:
        """Resume every non-terminal saga from durable state (CLI entry point)."""

        session = self.new_session()
        events = EventCollector()
        outbox = OutboxRepository(session)

        def flush_events() -> None:
            for event in events.drain():
                outbox.add(event, self.clock.now())

        saga = self._make_saga(session, events, flush_events)
        try:
            changed = saga.recover_all()
            if changed and self.settings.outbox_relay_mode.lower() == "sync":
                self.relay.publish_pending(limit=self.settings.outbox_batch_size)
            return changed
        finally:
            session.close()


def _create_publisher(settings: Settings) -> EventPublisher:
    if settings.broker_backend.lower() == "rabbitmq":
        # Imported lazily so the memory backend works even when pika is absent.
        from app.messaging.rabbitmq import RabbitMQEventBus

        return RabbitMQEventBus(settings)
    return InMemoryEventBus()


def _create_cache(settings: Settings) -> Cache:
    backend = settings.cache_backend.lower()
    if backend == "redis":
        return RedisCache(settings.redis_url)
    if backend == "memory":
        return InMemoryCache()
    return NullCache()


def build_application(
    settings: Settings,
    *,
    engine: Engine | None = None,
    session_factory: sessionmaker[Session] | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
    health_probe: HealthProbe | None = None,
    publisher: EventPublisher | None = None,
    cache: Cache | None = None,
) -> Application:
    """Wire every module and infrastructure adapter behind their ports."""

    engine = engine or build_engine(settings.database_url)
    factory = session_factory or sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    clock = clock or SystemClock()
    bus = publisher or _create_publisher(settings)
    relay = ApplicationRelay(factory, bus, clock)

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
        settings=settings,
        cache=cache or _create_cache(settings),
        cache_enabled=settings.cache_enabled,
        cache_ttl_seconds=settings.cache_ttl_seconds,
        idempotency_store=IdempotencyStore(factory),
        relay=relay,
    )


__all__ = [
    "AppScope",
    "Application",
    "ApplicationRelay",
    "EventCollector",
    "build_application",
]
