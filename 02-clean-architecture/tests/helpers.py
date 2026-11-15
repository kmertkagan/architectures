"""HTTP helpers shared by API tests."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient


def create_customer(
    client: TestClient,
    *,
    name: str = "Ada Lovelace",
    email: str = "ada@example.com",
    phone: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"name": name, "email": email}
    if phone is not None:
        payload["phone"] = phone
    response = client.post("/api/v1/customers", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def create_product(
    client: TestClient,
    *,
    name: str = "Mechanical Keyboard",
    price: str = "129.90",
    stock_quantity: int = 10,
    description: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": name,
        "price": price,
        "stock_quantity": stock_quantity,
    }
    if description is not None:
        payload["description"] = description
    response = client.post("/api/v1/products", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def add_cart_item(
    client: TestClient,
    customer_id: int,
    product_id: int,
    quantity: int = 1,
) -> dict[str, Any]:
    response = client.post(
        f"/api/v1/customers/{customer_id}/cart/items",
        json={"product_id": product_id, "quantity": quantity},
    )
    assert response.status_code == 200, response.text
    return response.json()


def checkout(
    client: TestClient,
    customer_id: int,
    *,
    card_number: str = "4242424242424242",
    card_holder: str = "Ada Lovelace",
) -> Any:
    return client.post(
        f"/api/v1/customers/{customer_id}/orders",
        json={
            "payment": {
                "card_number": card_number,
                "card_holder": card_holder,
            }
        },
    )


def cancel_order(client: TestClient, order_id: int) -> Any:
    return client.post(f"/api/v1/orders/{order_id}/cancel")
