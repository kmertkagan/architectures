"""Catalog service tests: products, pagination and atomic stock."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import FakeClock, memory_setup


@pytest.fixture()
def client():
    from catalog_service import schema
    from catalog_service.main import create_app

    engine, factory = memory_setup(schema)
    app = create_app(
        session_factory=factory,
        clock=FakeClock(),
        init_database_on_startup=False,
    )
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def create_product(client, **overrides):
    payload = {
        "name": "Mechanical Keyboard",
        "description": "Clicky",
        "price": "129.90",
        "stock_quantity": 10,
    }
    payload.update(overrides)
    return client.post("/api/v1/products", json=payload)


def test_create_product_returns_201_and_exact_money(client) -> None:
    response = create_product(client)

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["price"] == "129.90"
    assert body["stock_quantity"] == 10
    assert body["is_active"] is True


def test_list_products_supports_search_and_pagination(client) -> None:
    create_product(client, name="Mechanical Keyboard")
    create_product(client, name="Wireless Mouse", price="49.90")
    create_product(
        client, name="Retired Monitor", price="300.00", is_active=False
    )
    client.patch("/api/v1/products/3", json={"is_active": False})

    page = client.get(
        "/api/v1/products", params={"limit": 1, "offset": 0}
    ).json()
    search = client.get(
        "/api/v1/products", params={"search": "mouse"}
    ).json()
    inactive = client.get(
        "/api/v1/products", params={"is_active": "false"}
    ).json()

    assert page["total"] == 3
    assert len(page["items"]) == 1
    assert search["total"] == 1
    assert search["items"][0]["name"] == "Wireless Mouse"
    assert inactive["total"] == 1
    assert inactive["items"][0]["name"] == "Retired Monitor"


def test_get_and_update_product(client) -> None:
    created = create_product(client).json()

    fetched = client.get(f"/api/v1/products/{created['id']}")
    updated = client.patch(
        "/api/v1/products/1",
        json={"name": "Silent Keyboard", "price": "149.00"},
    )
    missing = client.get("/api/v1/products/999")

    assert fetched.status_code == 200
    assert updated.json()["name"] == "Silent Keyboard"
    assert updated.json()["price"] == "149.00"
    assert missing.status_code == 404
    assert missing.json()["error"]["details"]["resource"] == "product"


def test_product_validation_errors(client) -> None:
    empty_patch = client.patch("/api/v1/products/1", json={})
    negative_price = create_product(client, price="-1.00")
    negative_stock = create_product(client, stock_quantity=-1)

    for response in (empty_patch, negative_price, negative_stock):
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


def test_set_stock(client) -> None:
    create_product(client)

    response = client.patch(
        "/api/v1/products/1/stock", json={"stock_quantity": 3}
    )

    assert response.status_code == 200
    assert response.json()["stock_quantity"] == 3


def test_internal_reservation_is_atomic_and_releasable(client) -> None:
    create_product(client, stock_quantity=2)

    first = client.post(
        "/internal/products/1/reserve", json={"quantity": 2}
    )
    second = client.post(
        "/internal/products/1/reserve", json={"quantity": 1}
    )
    stock_after_reserve = client.get("/api/v1/products/1").json()[
        "stock_quantity"
    ]
    released = client.post(
        "/internal/products/1/release", json={"quantity": 2}
    )
    stock_after_release = client.get("/api/v1/products/1").json()[
        "stock_quantity"
    ]

    assert first.json() == {"reserved": True}
    assert second.json() == {"reserved": False}
    assert stock_after_reserve == 0
    assert released.status_code == 204
    assert stock_after_release == 2


def test_reservation_for_missing_product_is_404(client) -> None:
    response = client.post(
        "/internal/products/999/reserve", json={"quantity": 1}
    )

    assert response.status_code == 404


def test_health_reports_the_service_name(client) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["service"] == "catalog"
