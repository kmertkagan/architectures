"""HTTP-level notification tests."""

from tests.helpers import add_cart_item, checkout, create_customer, create_product


def test_notifications_are_listed_for_the_customer(client) -> None:
    customer = create_customer(client)
    product = create_product(client)
    add_cart_item(client, customer["id"], product["id"], 1)
    order = checkout(client, customer["id"]).json()

    response = client.get(f"/api/v1/customers/{customer['id']}/notifications")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    notification = body["items"][0]
    assert notification["type"] == "ORDER_CREATED"
    assert notification["order_id"] == order["id"]
    assert notification["recipient"] == "ada@example.com"
    assert str(order["id"]) in notification["subject"]
    assert notification["status"] == "SENT"


def test_unknown_customer_notifications_return_404(client) -> None:
    response = client.get("/api/v1/customers/999/notifications")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_notifications_are_paginated(client) -> None:
    customer = create_customer(client)
    product = create_product(client, stock_quantity=10)

    for quantity in (1, 2):
        add_cart_item(client, customer["id"], product["id"], quantity)
        checkout(client, customer["id"])

    page = client.get(
        f"/api/v1/customers/{customer['id']}/notifications",
        params={"limit": 1, "offset": 0},
    ).json()

    assert page["total"] == 2
    assert len(page["items"]) == 1
    assert page["limit"] == 1
    assert page["offset"] == 0
