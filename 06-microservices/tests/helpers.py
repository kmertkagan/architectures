"""Small helpers for driving the ordering API in tests."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from tests.conftest import FakeClock, memory_setup
from tests.fakes import FakeRemotes


def make_ordering_context(
    *,
    fakes: FakeRemotes | None = None,
    clock: FakeClock | None = None,
) -> tuple[TestClient, SimpleNamespace, object]:
    from ordering_service.main import create_app
    from ordering_service import schema

    fakes = fakes or FakeRemotes()
    engine, factory = memory_setup(schema)
    app = create_app(
        session_factory=factory,
        remotes=fakes.remotes,
        clock=clock or FakeClock(),
        init_database_on_startup=False,
    )
    context = SimpleNamespace(fakes=fakes)
    return TestClient(app), context, engine


def seed_catalog_and_customer(
    context: SimpleNamespace,
    *,
    stock: int = 10,
    price_cents: int = 12990,
    active: bool = True,
) -> None:
    context.fakes.customers.add(1, "Ada Lovelace", "ada@example.com")
    context.fakes.catalog.add(
        1,
        name="Mechanical Keyboard",
        price_cents=price_cents,
        stock=stock,
        is_active=active,
    )


def add_cart_item(
    client: TestClient,
    customer_id: int = 1,
    product_id: int = 1,
    quantity: int = 1,
):
    return client.post(
        f"/api/v1/customers/{customer_id}/cart/items",
        json={"product_id": product_id, "quantity": quantity},
    )


def get_cart(client: TestClient, customer_id: int = 1):
    return client.get(f"/api/v1/customers/{customer_id}/cart")


def checkout(
    client: TestClient,
    customer_id: int = 1,
    *,
    card_number: str = "4242424242424242",
    card_holder: str = "Ada Lovelace",
):
    return client.post(
        f"/api/v1/customers/{customer_id}/orders",
        json={
            "payment": {
                "card_number": card_number,
                "card_holder": card_holder,
            }
        },
    )


def cancel_order(client: TestClient, order_id: int):
    return client.post(f"/api/v1/orders/{order_id}/cancel")


def update_status(client: TestClient, order_id: int, status: str):
    return client.patch(
        f"/api/v1/orders/{order_id}/status", json={"status": status}
    )


def list_orders(client: TestClient, customer_id: int = 1, **params):
    return client.get(
        f"/api/v1/customers/{customer_id}/orders", params=params
    )
