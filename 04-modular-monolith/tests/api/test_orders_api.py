"""HTTP-level checkout, order history, cancellation and status tests."""

from tests.helpers import (
    add_cart_item,
    cancel_order,
    checkout,
    create_customer,
    create_product,
    update_status,
)


def _setup(client, *, stock: int = 10, quantity: int = 2, price: str = "129.90"):
    customer = create_customer(client)
    product = create_product(client, price=price, stock_quantity=stock)
    add_cart_item(client, customer["id"], product["id"], quantity)
    return customer, product


def test_checkout_returns_confirmed_order_and_clears_cart(client) -> None:
    customer, product = _setup(client, stock=10, quantity=2)

    response = checkout(client, customer["id"])

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "CONFIRMED"
    assert body["total"] == "259.80"
    assert body["items"][0]["product_name"] == "Mechanical Keyboard"
    assert body["items"][0]["quantity"] == 2
    assert body["payment"]["status"] == "SUCCESS"
    assert body["payment"]["provider"] == "simulated"
    assert body["payment"]["provider_reference"].startswith("SIM-")

    product_after = client.get(f"/api/v1/products/{product['id']}").json()
    cart_after = client.get(f"/api/v1/customers/{customer['id']}/cart").json()
    notifications = client.get(
        f"/api/v1/customers/{customer['id']}/notifications"
    ).json()

    assert product_after["stock_quantity"] == 8
    assert cart_after["items"] == []
    assert notifications["total"] == 1
    assert notifications["items"][0]["type"] == "ORDER_CREATED"


def test_spaced_card_number_is_accepted(client) -> None:
    customer, _ = _setup(client, quantity=1)

    response = checkout(client, customer["id"], card_number="4242 4242 4242 4242")

    assert response.status_code == 201


def test_declined_payment_returns_402_and_keeps_cart(client) -> None:
    customer, product = _setup(client, stock=10, quantity=2)

    response = checkout(
        client, customer["id"], card_number="4000 0000 0000 0002"
    )

    assert response.status_code == 402
    error = response.json()["error"]
    assert error["code"] == "payment_declined"
    assert error["details"]["reason"] == "card_declined"
    order_id = error["details"]["order_id"]

    order = client.get(f"/api/v1/orders/{order_id}").json()
    product_after = client.get(f"/api/v1/products/{product['id']}").json()
    cart_after = client.get(f"/api/v1/customers/{customer['id']}/cart").json()
    notifications = client.get(
        f"/api/v1/customers/{customer['id']}/notifications"
    ).json()

    assert order["status"] == "PAYMENT_FAILED"
    assert order["payment"]["status"] == "FAILED"
    assert order["payment"]["failure_reason"] == "card_declined"
    assert product_after["stock_quantity"] == 10
    assert len(cart_after["items"]) == 1
    assert notifications["total"] == 0


def test_empty_cart_cannot_be_checked_out(client) -> None:
    customer = create_customer(client)

    response = checkout(client, customer["id"])

    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "empty_cart"


def test_insufficient_stock_at_checkout_returns_409_and_rolls_back(client) -> None:
    customer, product = _setup(client, stock=2, quantity=2)
    # Another shopper takes the stock after this cart was filled.
    other = create_customer(client, name="Grace Hopper", email="grace@example.com")
    add_cart_item(client, other["id"], product["id"], 2)
    checkout(client, other["id"], card_holder="Grace Hopper")

    response = checkout(client, customer["id"])

    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "insufficient_stock"
    assert client.get(f"/api/v1/products/{product['id']}").json()["stock_quantity"] == 0
    # The request transaction rolled back, so no half-written order survives.
    orders = client.get(f"/api/v1/customers/{customer['id']}/orders").json()
    assert orders["total"] == 0


def test_checkout_for_a_missing_customer_returns_404(client) -> None:
    response = checkout(client, 999)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_cancel_restores_stock_and_refunds(client) -> None:
    customer, product = _setup(client, stock=10, quantity=2)
    order = checkout(client, customer["id"]).json()

    response = cancel_order(client, order["id"])

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "CANCELLED"
    assert body["cancelled_at"] is not None
    assert body["payment"]["status"] == "REFUNDED"

    product_after = client.get(f"/api/v1/products/{product['id']}").json()
    notifications = client.get(
        f"/api/v1/customers/{customer['id']}/notifications"
    ).json()

    assert product_after["stock_quantity"] == 10
    assert notifications["total"] == 2
    assert {item["type"] for item in notifications["items"]} == {
        "ORDER_CREATED",
        "ORDER_CANCELLED",
    }


def test_double_cancel_returns_409(client) -> None:
    customer, _ = _setup(client, quantity=1)
    order = checkout(client, customer["id"]).json()
    cancel_order(client, order["id"])

    response = cancel_order(client, order["id"])

    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "already_cancelled"


def test_payment_failed_order_cannot_be_cancelled(client) -> None:
    customer, _ = _setup(client, quantity=1)
    declined = checkout(
        client, customer["id"], card_number="4000000000000002"
    ).json()
    order_id = declined["error"]["details"]["order_id"]

    response = cancel_order(client, order_id)

    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "invalid_transition"


def test_status_transitions_and_invalid_transition(client) -> None:
    customer, _ = _setup(client, quantity=1)
    order = checkout(client, customer["id"]).json()

    shipped = update_status(client, order["id"], "SHIPPED")
    delivered = update_status(client, order["id"], "DELIVERED")
    backwards = update_status(client, order["id"], "SHIPPED")

    assert shipped.status_code == 200
    assert shipped.json()["status"] == "SHIPPED"
    assert delivered.status_code == 200
    assert delivered.json()["status"] == "DELIVERED"
    assert backwards.status_code == 409
    assert backwards.json()["error"]["details"]["reason"] == "invalid_transition"


def test_orders_can_be_listed_and_filtered(client) -> None:
    customer = create_customer(client)
    product = create_product(client, stock_quantity=10)

    add_cart_item(client, customer["id"], product["id"], 1)
    first = checkout(client, customer["id"]).json()
    add_cart_item(client, customer["id"], product["id"], 2)
    second = checkout(client, customer["id"]).json()

    page = client.get(
        f"/api/v1/customers/{customer['id']}/orders",
        params={"limit": 10, "offset": 0},
    ).json()
    assert page["total"] == 2
    assert [item["id"] for item in page["items"]] == [second["id"], first["id"]]

    cancel_order(client, first["id"])
    cancelled = client.get(
        f"/api/v1/customers/{customer['id']}/orders",
        params={"status": "CANCELLED"},
    ).json()
    assert cancelled["total"] == 1
    assert cancelled["items"][0]["id"] == first["id"]


def test_order_validation_errors(client) -> None:
    customer = create_customer(client)

    missing_payment = client.post(
        f"/api/v1/customers/{customer['id']}/orders", json={}
    )
    bad_card = client.post(
        f"/api/v1/customers/{customer['id']}/orders",
        json={"payment": {"card_number": "not-a-card", "card_holder": "Ada"}},
    )
    bad_status = client.patch(
        "/api/v1/orders/1/status", json={"status": "NOT_A_STATUS"}
    )

    assert missing_payment.status_code == 422
    assert bad_card.status_code == 422
    assert bad_status.status_code == 422
    assert missing_payment.json()["error"]["code"] == "validation_error"


def test_missing_order_or_customer_returns_404(client) -> None:
    missing_order = client.get("/api/v1/orders/999")
    missing_customer = client.get("/api/v1/customers/999/orders")

    assert missing_order.status_code == 404
    assert missing_customer.status_code == 404
    assert missing_order.json()["error"]["code"] == "not_found"
