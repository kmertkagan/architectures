"""HTTP-level cart tests."""

from tests.helpers import add_cart_item, create_customer, create_product


def test_new_customer_has_an_empty_cart(client) -> None:
    customer = create_customer(client)

    response = client.get(f"/api/v1/customers/{customer['id']}/cart")

    assert response.status_code == 200
    body = response.json()
    assert body["customer_id"] == customer["id"]
    assert body["items"] == []
    assert body["total"] == "0.00"


def test_add_update_and_remove_cart_items(client) -> None:
    customer = create_customer(client)
    product = create_product(client, price="12.50", stock_quantity=5)

    added = client.post(
        f"/api/v1/customers/{customer['id']}/cart/items",
        json={"product_id": product["id"], "quantity": 2},
    )
    updated = client.patch(
        f"/api/v1/customers/{customer['id']}/cart/items/{product['id']}",
        json={"quantity": 3},
    )
    removed = client.delete(
        f"/api/v1/customers/{customer['id']}/cart/items/{product['id']}"
    )

    assert added.status_code == 200
    assert added.json()["total"] == "25.00"
    assert updated.json()["items"][0]["quantity"] == 3
    assert removed.status_code == 200
    assert removed.json()["items"] == []


def test_adding_same_product_merges_quantities(client) -> None:
    customer = create_customer(client)
    product = create_product(client, stock_quantity=10)

    add_cart_item(client, customer["id"], product["id"], 1)
    cart = add_cart_item(client, customer["id"], product["id"], 2).json()

    assert len(cart["items"]) == 1
    assert cart["items"][0]["quantity"] == 3


def test_cart_respects_stock_boundaries(client) -> None:
    customer = create_customer(client)
    product = create_product(client, stock_quantity=2)

    response = client.post(
        f"/api/v1/customers/{customer['id']}/cart/items",
        json={"product_id": product["id"], "quantity": 3},
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["details"]["reason"] == "insufficient_stock"
    assert error["details"]["available"] == 2


def test_cart_total_uses_current_price(client) -> None:
    customer = create_customer(client)
    product = create_product(client, price="10.00")
    add_cart_item(client, customer["id"], product["id"], 1)

    client.patch(f"/api/v1/products/{product['id']}", json={"price": "11.00"})
    cart = client.get(f"/api/v1/customers/{customer['id']}/cart").json()

    assert cart["total"] == "11.00"


def test_cart_not_found_cases(client) -> None:
    customer = create_customer(client)
    product = create_product(client)

    missing_customer = client.get("/api/v1/customers/999/cart")
    missing_product = client.post(
        f"/api/v1/customers/{customer['id']}/cart/items",
        json={"product_id": 999, "quantity": 1},
    )
    missing_item = client.delete(
        f"/api/v1/customers/{customer['id']}/cart/items/{product['id']}"
    )

    assert missing_customer.status_code == 404
    assert missing_product.status_code == 404
    assert missing_item.status_code == 404
