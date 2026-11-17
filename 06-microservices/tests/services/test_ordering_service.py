"""Ordering service tests: the distributed checkout against fake peers.

The fakes implement the same ports the HTTP adapters implement. Everything
inside the ordering deployable is real: FastAPI, SQLAlchemy, the transaction
boundary, the compensation logic and the post-commit hooks.
"""

from __future__ import annotations

import pytest

from ordering_service.errors import RemoteUnavailableError
from tests.helpers import (
    add_cart_item,
    cancel_order,
    checkout,
    get_cart,
    list_orders,
    make_ordering_context,
    seed_catalog_and_customer,
    update_status,
)


@pytest.fixture()
def ctx():
    client, context, engine = make_ordering_context()
    seed_catalog_and_customer(context)
    with client:
        yield client, context
    engine.dispose()


# --- cart ------------------------------------------------------------------


def test_cart_is_created_lazily_and_enriched_from_catalog(ctx) -> None:
    client, _ = ctx

    response = get_cart(client)

    assert response.status_code == 200
    body = response.json()
    assert body["customer_id"] == 1
    assert body["items"] == []
    assert body["total"] == "0.00"


def test_cart_requires_an_existing_customer(ctx) -> None:
    client, _ = ctx

    response = get_cart(client, customer_id=999)

    assert response.status_code == 404
    assert response.json()["error"]["details"]["resource"] == "customer"


def test_add_item_accumulates_and_prices_from_catalog(ctx) -> None:
    client, _ = ctx

    first = add_cart_item(client, quantity=1)
    second = add_cart_item(client, quantity=1)

    assert first.status_code == 200
    body = second.json()
    assert len(body["items"]) == 1
    assert body["items"][0]["product_name"] == "Mechanical Keyboard"
    assert body["items"][0]["quantity"] == 2
    assert body["items"][0]["unit_price"] == "129.90"
    assert body["total"] == "259.80"


def test_add_item_rejects_missing_inactive_and_oversold_products(ctx) -> None:
    client, context = ctx

    missing = add_cart_item(client, product_id=999)
    context.fakes.catalog.add(
        2, name="Retired", price_cents=100, stock=5, is_active=False
    )
    inactive = add_cart_item(client, product_id=2)
    too_many = add_cart_item(client, quantity=11)

    assert missing.status_code == 404
    assert inactive.status_code == 409
    assert inactive.json()["error"]["details"]["reason"] == "product_unavailable"
    assert too_many.status_code == 409
    assert too_many.json()["error"]["details"]["reason"] == "insufficient_stock"


def test_update_and_remove_cart_items(ctx) -> None:
    client, _ = ctx
    add_cart_item(client, quantity=1)

    updated = client.patch(
        "/api/v1/customers/1/cart/items/1", json={"quantity": 3}
    )
    removed = client.delete("/api/v1/customers/1/cart/items/1")
    missing = client.delete("/api/v1/customers/1/cart/items/1")

    assert updated.json()["items"][0]["quantity"] == 3
    assert updated.json()["total"] == "389.70"
    assert removed.json()["items"] == []
    assert missing.status_code == 404


def test_cart_marks_a_product_that_disappeared(ctx) -> None:
    client, context = ctx
    add_cart_item(client)

    context.fakes.catalog.rows.clear()
    body = get_cart(client).json()

    assert body["items"][0]["product_name"] == "(unavailable product)"
    assert body["items"][0]["unit_price"] == "0.00"
    assert body["total"] == "0.00"


# --- checkout --------------------------------------------------------------


def test_checkout_confirms_order_across_services(ctx) -> None:
    client, context = ctx
    add_cart_item(client, quantity=2)

    response = checkout(client)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "CONFIRMED"
    assert body["total"] == "259.80"
    assert body["items"][0]["product_name"] == "Mechanical Keyboard"
    assert body["payment"]["status"] == "SUCCESS"
    assert body["payment"]["provider"] == "simulated"

    assert context.fakes.catalog.stock(1) == 8
    assert get_cart(client).json()["items"] == []
    assert context.fakes.notifications.placed == [
        {
            "order_id": 1,
            "customer_id": 1,
            "customer_name": "Ada Lovelace",
            "recipient": "ada@example.com",
            "amount_cents": 25980,
        }
    ]
    # The ordering database stores no payment row.
    assert body["payment"]["provider_reference"] == "SIM-TEST0001"


def test_declined_payment_returns_402_and_compensates(ctx) -> None:
    client, context = ctx
    add_cart_item(client, quantity=2)

    response = checkout(client, card_number="4000000000000002")

    assert response.status_code == 402
    error = response.json()["error"]
    assert error["code"] == "payment_declined"
    assert error["details"]["reason"] == "card_declined"
    order_id = error["details"]["order_id"]

    order = client.get(f"/api/v1/orders/{order_id}").json()
    assert order["status"] == "PAYMENT_FAILED"
    assert order["payment"]["status"] == "FAILED"
    assert context.fakes.catalog.stock(1) == 10
    assert len(get_cart(client).json()["items"]) == 1
    assert context.fakes.notifications.placed == []


def test_empty_cart_cannot_be_checked_out(ctx) -> None:
    client, context = ctx

    response = checkout(client)

    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "empty_cart"
    assert context.fakes.payments.charge_calls == 0


def test_checkout_for_missing_customer_is_404(ctx) -> None:
    client, _ = ctx

    response = checkout(client, customer_id=999)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_insufficient_stock_before_reservation_rolls_back(ctx) -> None:
    client, context = ctx
    add_cart_item(client, quantity=10)

    # Another shopper wins one unit first, using the same fake catalog.
    context.fakes.customers.add(2, "Grace Hopper", "grace@example.com")
    add_cart_item(client, customer_id=2, quantity=1)
    assert checkout(client, customer_id=2).status_code == 201

    response = checkout(client)

    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "insufficient_stock"
    assert context.fakes.catalog.stock(1) == 9
    assert list_orders(client).json()["total"] == 0
    assert list_orders(client, customer_id=2).json()["total"] == 1


def test_reservation_race_compensates_earlier_lines(ctx) -> None:
    client, context = ctx
    context.fakes.catalog.add(2, name="Mouse", price_cents=4990, stock=5)
    add_cart_item(client, product_id=1, quantity=1)
    add_cart_item(client, product_id=2, quantity=1)
    context.fakes.catalog.fail_reserve_for.add(2)

    response = checkout(client)

    assert response.status_code == 409
    assert response.json()["error"]["details"]["product_id"] == 2
    # The first reservation was compensated; the second never happened.
    assert context.fakes.catalog.stock(1) == 10
    assert context.fakes.catalog.stock(2) == 5
    assert list_orders(client).json()["total"] == 0


def test_charge_transport_failure_releases_stock_and_rolls_back(ctx) -> None:
    client, context = ctx
    add_cart_item(client, quantity=2)
    context.fakes.payments.fail_with = RemoteUnavailableError(
        "payments", "connection failed"
    )

    response = checkout(client)

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "upstream_unavailable"
    assert context.fakes.catalog.stock(1) == 10
    assert list_orders(client).json()["total"] == 0
    assert len(get_cart(client).json()["items"]) == 1


def test_notification_failure_after_commit_does_not_fail_checkout(ctx) -> None:
    client, context = ctx
    add_cart_item(client, quantity=1)
    context.fakes.notifications.fail = True

    response = checkout(client)

    assert response.status_code == 201
    assert response.json()["status"] == "CONFIRMED"
    assert list_orders(client).json()["total"] == 1
    assert context.fakes.notifications.placed == []


# --- cancellation and fulfilment -------------------------------------------


def test_cancel_refunds_and_releases_stock(ctx) -> None:
    client, context = ctx
    add_cart_item(client, quantity=2)
    order = checkout(client).json()

    response = cancel_order(client, order["id"])

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "CANCELLED"
    assert body["cancelled_at"] is not None
    assert body["payment"]["status"] == "REFUNDED"
    assert context.fakes.catalog.stock(1) == 10
    assert context.fakes.notifications.cancelled == [
        {
            "order_id": 1,
            "customer_id": 1,
            "customer_name": "Ada Lovelace",
            "recipient": "ada@example.com",
            "amount_cents": 25980,
        }
    ]


def test_double_cancel_is_a_409(ctx) -> None:
    client, _ = ctx
    add_cart_item(client)
    order = checkout(client).json()
    cancel_order(client, order["id"])

    response = cancel_order(client, order["id"])

    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "already_cancelled"


def test_payment_failed_order_cannot_be_cancelled(ctx) -> None:
    client, _ = ctx
    add_cart_item(client)
    declined = checkout(client, card_number="4000000000000002").json()
    order_id = declined["error"]["details"]["order_id"]

    response = cancel_order(client, order_id)

    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "invalid_transition"


def test_status_transitions_and_invalid_transition(ctx) -> None:
    client, _ = ctx
    add_cart_item(client)
    order = checkout(client).json()

    shipped = update_status(client, order["id"], "SHIPPED")
    delivered = update_status(client, order["id"], "DELIVERED")
    backwards = update_status(client, order["id"], "SHIPPED")
    unknown = update_status(client, order["id"], "NOT_A_STATUS")

    assert shipped.status_code == 200
    assert shipped.json()["status"] == "SHIPPED"
    assert delivered.json()["status"] == "DELIVERED"
    assert backwards.status_code == 409
    assert backwards.json()["error"]["details"]["reason"] == "invalid_transition"
    assert unknown.status_code == 422


def test_orders_can_be_listed_and_filtered(ctx) -> None:
    client, _ = ctx
    add_cart_item(client, quantity=1)
    first = checkout(client).json()
    add_cart_item(client, quantity=2)
    second = checkout(client).json()

    page = list_orders(client, limit=10, offset=0).json()
    assert page["total"] == 2
    assert [item["id"] for item in page["items"]] == [second["id"], first["id"]]

    cancel_order(client, first["id"])
    cancelled = list_orders(client, status="CANCELLED").json()
    assert cancelled["total"] == 1
    assert cancelled["items"][0]["id"] == first["id"]


def test_missing_order_or_customer_is_404(ctx) -> None:
    client, _ = ctx

    missing_order = client.get("/api/v1/orders/999")
    missing_customer = list_orders(client, customer_id=999)

    assert missing_order.status_code == 404
    assert missing_customer.status_code == 404


def test_checkout_validation_errors(ctx) -> None:
    client, _ = ctx

    missing_payment = client.post(
        "/api/v1/customers/1/orders", json={}
    )
    bad_card = client.post(
        "/api/v1/customers/1/orders",
        json={"payment": {"card_number": "nope", "card_holder": "Ada"}},
    )

    assert missing_payment.status_code == 422
    assert bad_card.status_code == 422
    assert missing_payment.json()["error"]["code"] == "validation_error"


def test_health_reports_the_service_name(ctx) -> None:
    client, _ = ctx

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["service"] == "ordering"
