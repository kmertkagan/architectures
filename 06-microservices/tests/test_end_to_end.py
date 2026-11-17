"""End-to-end tests across all six deployables, wired with the real adapters.

Every request enters through the gateway, crosses to the ordering service and
then to whichever peer owns the data. Each hop uses the production ``httpx``
code, so these tests fail if a payload shape, status code or error envelope
drifts between two services.
"""

from __future__ import annotations

import pytest

from tests.conftest import FakeClock
from tests.stack import Stack


@pytest.fixture()
def stack():
    instance = Stack(FakeClock())
    try:
        yield instance
    finally:
        instance.close()


@pytest.fixture()
def gateway(stack: Stack):
    return stack.gateway


def _create_customer(gateway, *, email: str = "ada@example.com") -> dict:
    response = gateway.post(
        "/api/v1/customers",
        json={"name": "Ada Lovelace", "email": email, "phone": "+90 555"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_product(gateway, *, stock: int = 10, price: str = "129.90") -> dict:
    response = gateway.post(
        "/api/v1/products",
        json={
            "name": "Mechanical Keyboard",
            "description": "Clicky",
            "price": price,
            "stock_quantity": stock,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _checkout(gateway, customer_id: int, *, card: str = "4242424242424242"):
    return gateway.post(
        f"/api/v1/customers/{customer_id}/orders",
        json={
            "payment": {"card_number": card, "card_holder": "Ada Lovelace"}
        },
    )


def test_full_purchase_flow_crosses_all_five_services(
    gateway, stack: Stack
) -> None:
    customer = _create_customer(gateway)
    product = _create_product(gateway, stock=10)

    empty_cart = gateway.get(f"/api/v1/customers/{customer['id']}/cart")
    assert empty_cart.status_code == 200
    assert empty_cart.json()["items"] == []

    added = gateway.post(
        f"/api/v1/customers/{customer['id']}/cart/items",
        json={"product_id": product["id"], "quantity": 2},
    )
    assert added.status_code == 200
    assert added.json()["total"] == "259.80"

    checked_out = _checkout(gateway, customer["id"])

    assert checked_out.status_code == 201, checked_out.text
    order = checked_out.json()
    assert order["status"] == "CONFIRMED"
    assert order["total"] == "259.80"
    assert order["payment"]["status"] == "SUCCESS"
    assert order["payment"]["provider_reference"].startswith("SIM-")

    # The catalog service owns the stock and now reports 8.
    stock = gateway.get(f"/api/v1/products/{product['id']}").json()
    assert stock["stock_quantity"] == 8

    # The ordering service cleared its cart.
    assert gateway.get(
        f"/api/v1/customers/{customer['id']}/cart"
    ).json()["items"] == []

    # The notifications service composed and stored the simulated e-mail.
    notifications = gateway.get(
        f"/api/v1/customers/{customer['id']}/notifications"
    ).json()
    assert notifications["total"] == 1
    message = notifications["items"][0]
    assert message["type"] == "ORDER_CREATED"
    assert message["recipient"] == "ada@example.com"
    assert "259.80" in message["body"]
    assert "microservices lab" in message["body"]

    stored = gateway.get(f"/api/v1/orders/{order['id']}").json()
    assert stored["status"] == "CONFIRMED"


def test_declined_payment_compensates_stock_across_services(
    gateway, stack: Stack
) -> None:
    customer = _create_customer(gateway)
    product = _create_product(gateway, stock=5)
    gateway.post(
        f"/api/v1/customers/{customer['id']}/cart/items",
        json={"product_id": product["id"], "quantity": 3},
    )

    response = _checkout(
        gateway, customer["id"], card="4000000000000002"
    )

    assert response.status_code == 402
    details = response.json()["error"]["details"]
    assert details["reason"] == "card_declined"

    failed_order = gateway.get(f"/api/v1/orders/{details['order_id']}").json()
    assert failed_order["status"] == "PAYMENT_FAILED"
    assert failed_order["payment"]["status"] == "FAILED"

    # The reservation made before the decline was released again.
    stock = gateway.get(f"/api/v1/products/{product['id']}").json()
    assert stock["stock_quantity"] == 5
    # The cart is untouched, so the shopper can retry.
    assert gateway.get(
        f"/api/v1/customers/{customer['id']}/cart"
    ).json()["items"][0]["quantity"] == 3
    # A declined payment sends no confirmation e-mail.
    assert gateway.get(
        f"/api/v1/customers/{customer['id']}/notifications"
    ).json()["total"] == 0


def test_cancellation_refunds_and_restocks_through_three_services(
    gateway, stack: Stack
) -> None:
    customer = _create_customer(gateway)
    product = _create_product(gateway, stock=10)
    gateway.post(
        f"/api/v1/customers/{customer['id']}/cart/items",
        json={"product_id": product["id"], "quantity": 2},
    )
    order = _checkout(gateway, customer["id"]).json()

    cancelled = gateway.post(f"/api/v1/orders/{order['id']}/cancel")

    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["status"] == "CANCELLED"
    assert body["payment"]["status"] == "REFUNDED"
    assert gateway.get(
        f"/api/v1/products/{product['id']}"
    ).json()["stock_quantity"] == 10

    notifications = gateway.get(
        f"/api/v1/customers/{customer['id']}/notifications"
    ).json()
    assert [item["type"] for item in notifications["items"]] == [
        "ORDER_CANCELLED",
        "ORDER_CREATED",
    ]


def test_stock_is_reserved_atomically_under_competition(
    gateway, stack: Stack
) -> None:
    first = _create_customer(gateway, email="first@example.com")
    second = _create_customer(gateway, email="second@example.com")
    product = _create_product(gateway, stock=1)

    gateway.post(
        f"/api/v1/customers/{first['id']}/cart/items",
        json={"product_id": product["id"], "quantity": 1},
    )
    gateway.post(
        f"/api/v1/customers/{second['id']}/cart/items",
        json={"product_id": product["id"], "quantity": 1},
    )

    winner = _checkout(gateway, first["id"])
    loser = _checkout(gateway, second["id"])

    assert winner.status_code == 201
    assert loser.status_code == 409
    assert loser.json()["error"]["details"]["reason"] == "insufficient_stock"
    assert gateway.get(
        f"/api/v1/products/{product['id']}"
    ).json()["stock_quantity"] == 0
    assert gateway.get(
        f"/api/v1/customers/{second['id']}/orders"
    ).json()["total"] == 0


def test_notifications_keep_the_public_404_for_unknown_customer(
    gateway, stack: Stack
) -> None:
    response = gateway.get("/api/v1/customers/999/notifications")

    assert response.status_code == 404
    assert response.json()["error"]["details"]["resource"] == "customer"


def test_missing_resources_keep_their_envelopes_end_to_end(
    gateway, stack: Stack
) -> None:
    customer = _create_customer(gateway)

    missing_product = gateway.get("/api/v1/products/999")
    missing_order = gateway.get("/api/v1/orders/999")
    missing_cart_item = gateway.post(
        f"/api/v1/customers/{customer['id']}/cart/items",
        json={"product_id": 999, "quantity": 1},
    )

    for response in (missing_product, missing_order, missing_cart_item):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"


def test_a_dead_peer_surfaces_as_502_not_a_fake_success(
    gateway, stack: Stack
) -> None:
    customer = _create_customer(gateway)
    product = _create_product(gateway)
    gateway.post(
        f"/api/v1/customers/{customer['id']}/cart/items",
        json={"product_id": product["id"], "quantity": 1},
    )

    stack.catalog.transport.fail = True
    try:
        response = _checkout(gateway, customer["id"])
    finally:
        stack.catalog.transport.fail = False

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "upstream_unavailable"
    # The order transaction rolled back; nothing claims to be confirmed.
    assert gateway.get(
        f"/api/v1/customers/{customer['id']}/orders"
    ).json()["total"] == 0


def test_health_endpoints_stay_local(stack: Stack) -> None:
    for service in (
        stack.customers,
        stack.catalog,
        stack.payments,
        stack.notifications,
        stack.ordering,
    ):
        body = service.client.get("/health").json()
        assert body["status"] == "ok"
        assert body["database"] == "ok"

    assert stack.gateway.get("/health").json() == {
        "status": "ok",
        "service": "gateway",
    }
