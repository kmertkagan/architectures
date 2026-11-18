"""Messaging tests: the event vocabulary, the bus and eventual consistency.

These tests cover the new Phase 5 seam:

* events survive a JSON round trip;
* the in-memory bus routes by event type;
* a successful checkout publishes exactly one ``OrderPlaced`` after commit;
* a decline publishes nothing;
* cancellation adds ``OrderCancelled``;
* a rollback publishes nothing;
* a broker failure leaves the outbox row pending for a later retry.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.adapters.notification_events import NotificationEventConsumer
from app.composition import build_application
from app.config import get_settings
from app.main import create_app
from app.messaging.broker import EventPublishError
from app.messaging.events import (
    OrderCancelled,
    OrderLinePayload,
    OrderPlaced,
    from_message,
    to_message,
)
from app.messaging.memory import InMemoryEventBus
from app.outbox.repository import OutboxRepository
from tests.fakes import FailingEventPublisher
from tests.helpers import (
    add_cart_item,
    cancel_order,
    checkout,
    create_customer,
    create_product,
)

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


# ---------------------------------------------------------------------------
# Vocabulary and adapter
# ---------------------------------------------------------------------------


def test_order_placed_round_trips_through_json() -> None:
    event = _placed()

    restored = from_message(json.loads(json.dumps(to_message(event))))

    assert restored == event
    assert restored.event_type == "order.placed"


def test_order_cancelled_round_trips_through_json() -> None:
    event = _cancelled()

    restored = from_message(json.loads(json.dumps(to_message(event))))

    assert restored == event
    assert restored.event_type == "order.cancelled"


def test_in_memory_bus_dispatches_only_to_matching_handlers() -> None:
    bus = InMemoryEventBus()
    seen: list[object] = []
    bus.subscribe(OrderPlaced, seen.append)

    bus.publish(_placed())
    bus.publish(_cancelled())

    assert len(bus.published) == 2
    assert seen == [_placed()]


# ---------------------------------------------------------------------------
# Publishing after the order transaction
# ---------------------------------------------------------------------------


def test_checkout_publishes_order_placed_after_commit(client, event_bus) -> None:
    customer = create_customer(client)
    product = create_product(client, stock_quantity=10)
    add_cart_item(client, customer["id"], product["id"], 2)

    order = checkout(client, customer["id"]).json()

    assert len(event_bus.published) == 1
    event = event_bus.published[0]
    assert isinstance(event, OrderPlaced)
    assert event.order_id == order["id"]
    assert event.customer_id == customer["id"]
    assert event.recipient == "ada@example.com"
    assert event.amount_cents == 25980
    assert event.items[0].product_id == product["id"]
    assert event.items[0].quantity == 2
    assert event.items[0].line_total_cents == 25980

    notifications = client.get(
        f"/api/v1/customers/{customer['id']}/notifications"
    ).json()
    assert notifications["total"] == 1
    assert notifications["items"][0]["type"] == "ORDER_CREATED"


def test_declined_checkout_publishes_nothing(client, event_bus) -> None:
    customer = create_customer(client)
    product = create_product(client, stock_quantity=10)
    add_cart_item(client, customer["id"], product["id"], 2)

    response = checkout(
        client, customer["id"], card_number="4000000000000002"
    )

    assert response.status_code == 402
    assert event_bus.published == []
    notifications = client.get(
        f"/api/v1/customers/{customer['id']}/notifications"
    ).json()
    assert notifications["total"] == 0


def test_cancel_publishes_order_cancelled(client, event_bus) -> None:
    customer = create_customer(client)
    product = create_product(client, stock_quantity=10)
    add_cart_item(client, customer["id"], product["id"], 2)
    order = checkout(client, customer["id"]).json()

    cancel_order(client, order["id"])

    assert [type(event) for event in event_bus.published] == [
        OrderPlaced,
        OrderCancelled,
    ]
    cancelled = event_bus.published[1]
    assert isinstance(cancelled, OrderCancelled)
    assert cancelled.order_id == order["id"]
    assert cancelled.amount_cents == 25980
    assert cancelled.refunded is True

    notifications = client.get(
        f"/api/v1/customers/{customer['id']}/notifications"
    ).json()
    assert {item["type"] for item in notifications["items"]} == {
        "ORDER_CREATED",
        "ORDER_CANCELLED",
    }


def test_events_are_not_published_when_the_transaction_rolls_back(
    scope, event_bus
) -> None:
    """Checkout is a saga (it commits per step); cancellation is not.

    A rollback can still undo an operation that has not reached its own commit.
    Cancellation records ``OrderCancelled`` in the request collector and leaves
    publication to ``scope.commit``; rolling back must therefore publish nothing.
    """

    customer = scope.customers.create(name="Ada Lovelace", email="ada@example.com")
    product = scope.catalog.create_product(
        name="Mechanical Keyboard",
        description=None,
        price=Decimal("129.90"),
        stock_quantity=10,
    )
    scope.ordering.add_cart_item(customer.id, product.id, 2)
    result = scope.ordering.checkout(
        customer.id,
        card_number="4242424242424242",
        card_holder="Ada Lovelace",
    )
    scope.commit()  # publish the checkout saga's outbox row
    event_bus.reset()

    scope.ordering.cancel_order(result.order.id)

    assert len(scope.events.pending) == 1
    assert event_bus.published == []

    scope.rollback()

    assert event_bus.published == []


def test_consumer_writes_in_its_own_transaction(
    scope, application, event_bus
) -> None:
    customer = scope.customers.create(name="Ada Lovelace", email="ada@example.com")
    product = scope.catalog.create_product(
        name="Mechanical Keyboard",
        description=None,
        price=Decimal("129.90"),
        stock_quantity=10,
    )
    scope.ordering.add_cart_item(customer.id, product.id, 1)
    scope.ordering.checkout(
        customer.id,
        card_number="4242424242424242",
        card_holder="Ada Lovelace",
    )

    # Before publish: the order is pending in this session, no notification.
    assert (
        scope.notifications.list_for_customer(
            customer.id, limit=10, offset=0
        ).total
        == 0
    )

    scope.commit()

    assert len(event_bus.published) == 1
    fresh = application.scope()
    try:
        page = fresh.notifications.list_for_customer(
            customer.id, limit=10, offset=0
        )
        assert page.total == 1
        assert page.items[0].type.value == "ORDER_CREATED"
    finally:
        fresh.close()


# ---------------------------------------------------------------------------
# The broker outage that no longer loses an event
# ---------------------------------------------------------------------------


def test_publish_failure_retries_from_the_outbox(
    engine, session_factory, clock, fake_gateway
) -> None:
    publisher = FailingEventPublisher()
    application = build_application(
        get_settings(),
        engine=engine,
        session_factory=session_factory,
        gateway=fake_gateway,
        clock=clock,
        publisher=publisher,
    )
    scope = application.scope()
    try:
        customer = scope.customers.create(
            name="Ada Lovelace", email="ada@example.com"
        )
        product = scope.catalog.create_product(
            name="Mechanical Keyboard",
            description=None,
            price=Decimal("129.90"),
            stock_quantity=10,
        )
        scope.ordering.add_cart_item(customer.id, product.id, 2)
        scope.ordering.checkout(
            customer.id,
            card_number="4242424242424242",
            card_holder="Ada Lovelace",
        )

        # The outbox absorbs the broker failure: the commit succeeds and the
        # row stays pending. Phase 5 raised here and lost the notification.
        scope.commit()
    finally:
        scope.close()

    assert len(publisher.attempts) == 1
    with application.new_session() as session:
        rows = OutboxRepository(session).pending(10)
        assert len(rows) == 1
        assert rows[0].attempts == 1
        assert rows[0].last_error == "broker unavailable"

    fresh = application.scope()
    try:
        orders = fresh.ordering.list_orders(customer.id, limit=10, offset=0)
        assert orders.total == 1
        assert orders.items[0].status.value == "CONFIRMED"
        assert fresh.catalog.get_product(product.id).stock_quantity == 8
        assert (
            fresh.notifications.list_for_customer(
                customer.id, limit=10, offset=0
            ).total
            == 0
        )
    finally:
        fresh.close()

    # Once the broker recovers, the same durable row produces the notification.
    working = InMemoryEventBus()
    working.subscribe(
        OrderPlaced,
        NotificationEventConsumer(application.new_session, clock),
    )
    application.relay._publisher = working
    assert application.relay.publish_pending() == 1

    retry = application.scope()
    try:
        assert (
            retry.notifications.list_for_customer(
                customer.id, limit=10, offset=0
            ).total
            == 1
        )
    finally:
        retry.close()


def test_publish_failure_is_silent_at_http_level_but_retried_later(
    engine, session_factory, clock, fake_gateway
) -> None:
    application = build_application(
        get_settings(),
        engine=engine,
        session_factory=session_factory,
        gateway=fake_gateway,
        clock=clock,
        publisher=FailingEventPublisher(),
    )
    http_app = create_app(
        application=application, init_database_on_startup=False
    )

    with TestClient(http_app, raise_server_exceptions=False) as client:
        customer = create_customer(client)
        product = create_product(client, stock_quantity=10)
        add_cart_item(client, customer["id"], product["id"], 2)

        response = checkout(client, customer["id"])

        # Dependency teardown runs the relay after the response is produced, so
        # the client sees success. The order and stock are durable and the event
        # is still pending in the outbox instead of being silently lost.
        assert response.status_code == 201
        orders = client.get(
            f"/api/v1/customers/{customer['id']}/orders"
        ).json()
        assert orders["total"] == 1
        assert orders["items"][0]["status"] == "CONFIRMED"
        assert (
            client.get(f"/api/v1/products/{product['id']}").json()[
                "stock_quantity"
            ]
            == 8
        )
        assert (
            client.get(
                f"/api/v1/customers/{customer['id']}/notifications"
            ).json()["total"]
            == 0
        )

    with application.new_session() as session:
        assert OutboxRepository(session).count_pending() == 1

    working = InMemoryEventBus()
    working.subscribe(
        OrderPlaced,
        NotificationEventConsumer(application.new_session, clock),
    )
    application.relay._publisher = working
    assert application.relay.publish_pending() == 1

    scope = application.scope()
    try:
        assert (
            scope.notifications.list_for_customer(
                customer["id"], limit=10, offset=0
            ).total
            == 1
        )
    finally:
        scope.close()
