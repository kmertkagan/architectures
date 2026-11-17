"""Query-handler tests: reads come only from denormalized read tables."""

from __future__ import annotations

import pytest

from app.contracts import NotificationType, OrderStatus
from app.shared.errors import NotFoundError
from tests.helpers import add_cart_item, checkout, create_customer, create_product


def test_get_customer_reads_the_projected_copy(client, query_scope):
    created = create_customer(client)

    found = query_scope.queries.get_customer(created["id"])

    assert found.id == created["id"]
    assert found.email == "ada@example.com"
    assert found.name == "Ada Lovelace"
    with pytest.raises(NotFoundError):
        query_scope.queries.get_customer(999)


def test_get_product_and_list_pagination(client, query_scope):
    create_product(client, name="Mechanical Keyboard")
    create_product(client, name="Wireless Mouse")
    create_product(client, name="USB Cable")

    found = query_scope.queries.get_product(1)
    page = query_scope.queries.list_products(limit=2, offset=1)
    searched = query_scope.queries.list_products(limit=20, offset=0, search="mouse")
    active = query_scope.queries.list_products(limit=20, offset=0, is_active=True)

    assert found.name == "Mechanical Keyboard"
    assert found.price_cents == 12990
    assert [item.id for item in page.items] == [2, 3]
    assert page.total == 3
    assert searched.total == 1
    assert searched.items[0].name == "Wireless Mouse"
    assert active.total == 3
    with pytest.raises(NotFoundError):
        query_scope.queries.get_product(999)


def test_filter_by_active_flag(client, query_scope):
    create_product(client, name="Active")
    inactive = create_product(client, name="Inactive")
    client.patch(f"/api/v1/products/{inactive['id']}", json={"is_active": False})

    active = query_scope.queries.list_products(limit=20, offset=0, is_active=True)
    inactive_page = query_scope.queries.list_products(limit=20, offset=0, is_active=False)

    assert [item.name for item in active.items] == ["Active"]
    assert [item.name for item in inactive_page.items] == ["Inactive"]


def test_get_cart_uses_the_precomputed_view(client, query_scope):
    customer = create_customer(client)
    product = create_product(client, price="12.50")
    add_cart_item(client, customer["id"], product["id"], 2)

    cart = query_scope.queries.get_cart(customer["id"])

    assert cart.total_cents == 2500
    assert cart.items[0].line_total_cents == 2500
    assert cart.items[0].product_name == "Mechanical Keyboard"
    with pytest.raises(NotFoundError):
        query_scope.queries.get_cart(999)


def test_get_order_preserves_price_snapshots(client, query_scope):
    customer = create_customer(client)
    product = create_product(client, price="10.00", stock_quantity=5)
    add_cart_item(client, customer["id"], product["id"], 2)
    order_id = checkout(client, customer["id"]).json()["id"]
    client.patch(f"/api/v1/products/{product['id']}", json={"price": "99.00"})

    order = query_scope.queries.get_order(order_id)

    assert order.total_cents == 2000
    assert order.items[0].unit_price_cents == 1000
    assert order.status is OrderStatus.CONFIRMED
    assert order.payment is not None
    assert order.payment.amount_cents == 2000
    with pytest.raises(NotFoundError):
        query_scope.queries.get_order(999)


def test_list_orders_filters_by_customer_and_status(client, query_scope):
    first_customer = create_customer(client)
    other = create_customer(client, name="Grace Hopper", email="grace@example.com")
    product = create_product(client, stock_quantity=10)

    ids = []
    for customer in (first_customer, other):
        add_cart_item(client, customer["id"], product["id"], 1)
        ids.append(checkout(client, customer["id"], card_holder=customer["name"]).json()["id"])

    page = query_scope.queries.list_orders(
        first_customer["id"], limit=10, offset=0
    )
    cancelled_page = query_scope.queries.list_orders(
        first_customer["id"],
        limit=10,
        offset=0,
        status=OrderStatus.CANCELLED,
    )

    assert [order.id for order in page.items] == [ids[0]]
    assert page.total == 1
    assert cancelled_page.total == 0
    with pytest.raises(NotFoundError):
        query_scope.queries.list_orders(999, limit=10, offset=0)


def test_list_notifications_returns_projected_email(client, query_scope):
    customer = create_customer(client)
    product = create_product(client)
    add_cart_item(client, customer["id"], product["id"], 1)
    order = checkout(client, customer["id"]).json()

    page = query_scope.queries.list_notifications(customer["id"], limit=10, offset=0)

    assert page.total == 1
    notification = page.items[0]
    assert notification.type is NotificationType.ORDER_CREATED
    assert notification.order_id == order["id"]
    assert "simulated email from the CQRS lab" in notification.body
    with pytest.raises(NotFoundError):
        query_scope.queries.list_notifications(999, limit=10, offset=0)


def test_pagination_reports_total_before_the_window(client, query_scope):
    for index in range(3):
        create_product(client, name=f"Product {index}")

    page = query_scope.queries.list_products(limit=1, offset=2)

    assert page.total == 3
    assert len(page.items) == 1
    assert page.items[0].name == "Product 2"
