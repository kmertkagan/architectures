"""HTTP-level product tests."""

from tests.helpers import create_product


def test_create_product_serializes_money_as_decimal_string(client) -> None:
    response = client.post(
        "/api/v1/products",
        json={
            "name": "Mechanical Keyboard",
            "description": "Hot-swappable",
            "price": "129.90",
            "stock_quantity": 10,
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["price"] == "129.90"
    assert body["stock_quantity"] == 10
    assert body["is_active"] is True


def test_list_products_paginates_and_searches(client) -> None:
    create_product(client, name="Mechanical Keyboard")
    create_product(client, name="Wireless Mouse")
    create_product(client, name="USB Cable")

    page = client.get("/api/v1/products", params={"limit": 2, "offset": 1}).json()
    assert page["total"] == 3
    assert page["limit"] == 2
    assert page["offset"] == 1
    assert len(page["items"]) == 2

    search = client.get("/api/v1/products", params={"search": "mouse"}).json()
    assert search["total"] == 1
    assert search["items"][0]["name"] == "Wireless Mouse"


def test_list_products_filters_by_active_flag(client) -> None:
    active = create_product(client, name="Active")
    inactive = create_product(client, name="Inactive")
    client.patch(f"/api/v1/products/{inactive['id']}", json={"is_active": False})

    only_active = client.get("/api/v1/products", params={"is_active": "true"}).json()
    only_inactive = client.get(
        "/api/v1/products", params={"is_active": "false"}
    ).json()

    assert only_active["total"] == 1
    assert only_active["items"][0]["id"] == active["id"]
    assert only_inactive["total"] == 1


def test_update_product_and_stock(client) -> None:
    product = create_product(client, price="10.00", stock_quantity=5)

    updated = client.patch(
        f"/api/v1/products/{product['id']}",
        json={"name": "Updated Widget", "price": "12.50"},
    )
    restocked = client.patch(
        f"/api/v1/products/{product['id']}/stock",
        json={"stock_quantity": 42},
    )

    assert updated.status_code == 200
    assert updated.json()["price"] == "12.50"
    assert restocked.status_code == 200
    assert restocked.json()["stock_quantity"] == 42


def test_product_validation_errors(client) -> None:
    negative_price = client.post(
        "/api/v1/products",
        json={"name": "Bad", "price": "-1.00", "stock_quantity": 1},
    )
    too_precise = client.post(
        "/api/v1/products",
        json={"name": "Bad", "price": "10.999", "stock_quantity": 1},
    )
    negative_stock = client.post(
        "/api/v1/products",
        json={"name": "Bad", "price": "10.00", "stock_quantity": -1},
    )
    empty_patch = client.patch(
        f"/api/v1/products/{create_product(client)['id']}", json={}
    )

    assert negative_price.status_code == 422
    assert too_precise.status_code == 422
    assert negative_stock.status_code == 422
    assert empty_patch.status_code == 422


def test_missing_product_returns_404(client) -> None:
    response = client.get("/api/v1/products/999")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
