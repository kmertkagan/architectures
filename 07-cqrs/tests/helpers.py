"""Small HTTP helpers used by the API tests.

These helpers are intentionally identical to the ones in the earlier phases:
the public API must not change when the architecture behind it does.
"""

from __future__ import annotations


def create_customer(
    client,
    *,
    name: str = "Ada Lovelace",
    email: str = "ada@example.com",
    phone: str | None = None,
) -> dict:
    payload: dict[str, object] = {"name": name, "email": email}
    if phone is not None:
        payload["phone"] = phone
    response = client.post("/api/v1/customers", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def create_product(
    client,
    *,
    name: str = "Mechanical Keyboard",
    price: str = "129.90",
    stock_quantity: int = 10,
    description: str | None = "A noisy keyboard",
) -> dict:
    response = client.post(
        "/api/v1/products",
        json={
            "name": name,
            "description": description,
            "price": price,
            "stock_quantity": stock_quantity,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_cart_item(client, customer_id: int, product_id: int, quantity: int = 1):
    return client.post(
        f"/api/v1/customers/{customer_id}/cart/items",
        json={"product_id": product_id, "quantity": quantity},
    )


def checkout(
    client,
    customer_id: int,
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


def cancel_order(client, order_id: int):
    return client.post(f"/api/v1/orders/{order_id}/cancel")


def update_status(client, order_id: int, status: str):
    return client.patch(
        f"/api/v1/orders/{order_id}/status", json={"status": status}
    )
