"""Transactional outbox and idempotent consumer tests.

The relay is built directly from an injected session, publisher and clock so a
failure in the HTTP edge cannot hide a storage bug. The full HTTP path is
covered in ``test_messaging.py`` through ``application.relay``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.notification_events import NotificationEventConsumer
from app.messaging.events import (
    IntegrationEvent,
    OrderCancelled,
    OrderLinePayload,
    OrderPlaced,
    from_message,
    to_message,
)
from app.messaging.memory import InMemoryEventBus
from app.messaging.models import ProcessedEventModel
from app.modules.notifications.models import NotificationModel
from app.outbox.models import OutboxMessageModel
from app.outbox.relay import OutboxRelay
from app.outbox.repository import OutboxRepository
from app.shared.database import Base
from tests.fakes import FakeClock

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def _placed() -> OrderPlaced:
    return OrderPlaced(
        event_id="evt-placed",
        occurred_at=NOW,
        order_id=42,
        customer_id=1,
        customer_name="Ada Lovelace",
        recipient="ada@example.com",
        amount_cents=25980,
        items=(
            OrderLinePayload(
                product_id=7,
                product_name="Mechanical Keyboard",
                quantity=2,
                unit_price_cents=12990,
                line_total_cents=25980,
            ),
        ),
    )


def _cancelled() -> OrderCancelled:
    return OrderCancelled(
        event_id="evt-cancelled",
        occurred_at=NOW,
        order_id=42,
        customer_id=1,
        customer_name="Ada Lovelace",
        recipient="ada@example.com",
        amount_cents=25980,
        refunded=True,
    )


class FailingEventPublisher:
    """A broker that rejects every publish, with inspectable attempts."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error or RuntimeError("broker unavailable")
        self.attempts: list[IntegrationEvent] = []

    def publish(self, event: IntegrationEvent) -> None:
        self.attempts.append(event)
        raise self.error

    def close(self) -> None:
        pass


@pytest.fixture()
def outbox_tables(engine: Engine) -> None:
    """Ensure infrastructure tables exist even when only this module runs."""

    Base.metadata.create_all(bind=engine)


# ---------------------------------------------------------------------------
# Outbox relay
# ---------------------------------------------------------------------------


def test_outbox_message_is_published_and_marked(
    session_factory: sessionmaker[Session],
    clock: FakeClock,
    event_bus: InMemoryEventBus,
    outbox_tables: None,
) -> None:
    event = _placed()
    with session_factory() as session:
        OutboxRepository(session).add(event, clock.now())
        session.commit()

    with session_factory() as session:
        relay = OutboxRelay(OutboxRepository(session), event_bus, clock)
        assert relay.publish_pending() == 1

    assert event_bus.published == [event]

    with session_factory() as session:
        row = session.scalar(select(OutboxMessageModel))
        assert row is not None
        assert row.status == "PUBLISHED"
        assert row.published_at == clock.now()
        assert row.last_error is None
        assert row.attempts == 0


def test_failed_publish_stays_pending_then_succeeds_on_retry(
    session_factory: sessionmaker[Session],
    clock: FakeClock,
    event_bus: InMemoryEventBus,
    outbox_tables: None,
) -> None:
    with session_factory() as session:
        OutboxRepository(session).add(_placed(), clock.now())
        session.commit()

    failing = FailingEventPublisher()
    with session_factory() as session:
        relay = OutboxRelay(OutboxRepository(session), failing, clock)
        assert relay.publish_pending() == 0

    assert len(failing.attempts) == 1
    with session_factory() as session:
        row = session.scalar(select(OutboxMessageModel))
        assert row is not None
        assert row.status == "PENDING"
        assert row.attempts == 1
        assert row.published_at is None
        assert row.last_error is not None
        assert "broker unavailable" in row.last_error

    with session_factory() as session:
        working = OutboxRelay(OutboxRepository(session), event_bus, clock)
        assert working.publish_pending() == 1

    with session_factory() as session:
        row = session.scalar(select(OutboxMessageModel))
        assert row is not None
        assert row.status == "PUBLISHED"
        assert row.attempts == 1
        assert row.last_error is None
        assert event_bus.published == [_placed()]


def test_poison_message_does_not_block_the_batch(
    session_factory: sessionmaker[Session],
    clock: FakeClock,
    event_bus: InMemoryEventBus,
    outbox_tables: None,
) -> None:
    with session_factory() as session:
        repository = OutboxRepository(session)
        repository.add(_placed(), clock.now())
        session.add(
            OutboxMessageModel(
                event_id="evt-poison",
                event_type="unknown",
                payload_json="{not valid json",
                status="PENDING",
                attempts=0,
                created_at=clock.now(),
                updated_at=clock.now(),
            )
        )
        session.commit()

    with session_factory() as session:
        relay = OutboxRelay(OutboxRepository(session), event_bus, clock)
        assert relay.publish_pending() == 1
        assert OutboxRepository(session).count_pending() == 1

    assert event_bus.published == [_placed()]
    with session_factory() as session:
        poison = session.scalar(
            select(OutboxMessageModel).where(
                OutboxMessageModel.event_id == "evt-poison"
            )
        )
        assert poison is not None
        assert poison.status == "PENDING"
        assert poison.attempts == 1
        assert poison.last_error


# ---------------------------------------------------------------------------
# Idempotent consumer and event vocabulary
# ---------------------------------------------------------------------------


def test_redelivery_creates_one_notification_and_one_marker(
    session_factory: sessionmaker[Session],
    clock: FakeClock,
    outbox_tables: None,
) -> None:
    consumer = NotificationEventConsumer(session_factory, clock)
    event = _placed()

    consumer(event)
    consumer(event)

    with session_factory() as session:
        assert (
            session.scalar(select(func.count()).select_from(NotificationModel)) == 1
        )
        assert (
            session.scalar(select(func.count()).select_from(ProcessedEventModel)) == 1
        )


@pytest.mark.parametrize("event", [_placed(), _cancelled()])
def test_event_round_trips_through_wire_json(event: IntegrationEvent) -> None:
    wire = json.loads(json.dumps(to_message(event)))

    assert from_message(wire) == event
