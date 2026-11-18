"""HTTP cache behaviour at the API edge.

The middleware is registered by ``create_app`` in this phase, so these tests use
the real ``Application`` wiring and inspect its cache stats. The only override
is a local client built around the same in-memory database as the shared fixture.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.cache import InMemoryCache, NullCache
from app.cache.invalidation import cache_key, invalidation_prefixes
from app.cache.ports import Cache
from app.composition import Application
from app.main import create_app
from tests.helpers import add_cart_item, create_customer, create_product


@pytest.fixture()
def cache_client(
    application: Application,
) -> Iterator[tuple[TestClient, Application]]:
    http_app = create_app(application=application, init_database_on_startup=False)
    with TestClient(http_app) as client:
        yield client, application


def test_first_get_is_miss_second_is_hit(
    cache_client: tuple[TestClient, Application],
):
    client, application = cache_client
    cache: Cache = application.cache
    create_product(client)

    before = dict(cache.stats)
    first = client.get("/api/v1/products")
    second = client.get("/api/v1/products")

    assert first.status_code == 200
    assert first.json() == second.json()
    assert first.headers["x-cache"] == "MISS"
    assert second.headers["x-cache"] == "HIT"
    assert cache.stats["misses"] == before["misses"] + 1
    assert cache.stats["hits"] == before["hits"] + 1
    assert cache.stats["sets"] == before["sets"] + 1


def test_mutation_invalidates_product_and_cart_gets(
    cache_client: tuple[TestClient, Application],
):
    client, application = cache_client
    cache: Cache = application.cache
    customer = create_customer(client)
    product = create_product(client, stock_quantity=3)
    add_cart_item(client, customer["id"], product["id"], quantity=1)

    product_path = f"/api/v1/products/{product['id']}"
    cart_path = f"/api/v1/customers/{customer['id']}/cart"
    assert client.get(product_path).json()["stock_quantity"] == 3
    assert client.get(cart_path).json()["items"][0]["quantity"] == 1

    deletes_before = cache.stats["deletes"]
    stock = client.patch(f"{product_path}/stock", json={"stock_quantity": 7})
    assert stock.status_code == 200
    assert client.get(product_path).json()["stock_quantity"] == 7

    add_cart_item(client, customer["id"], product["id"], quantity=2)
    assert client.get(cart_path).json()["items"][0]["quantity"] == 3
    assert cache.stats["deletes"] > deletes_before


def test_disabled_cache_neither_stores_nor_serves(
    cache_client: tuple[TestClient, Application],
):
    client, application = cache_client
    cache: Cache = application.cache
    create_product(client)
    application.cache_enabled = False

    before = dict(cache.stats)
    first = client.get("/api/v1/products")
    second = client.get("/api/v1/products")

    assert first.json() == second.json()
    assert "x-cache" not in first.headers
    assert cache.stats["hits"] == before["hits"]
    assert cache.stats["misses"] == before["misses"]
    assert cache.stats["sets"] == before["sets"]


def test_null_cache_has_no_storage_and_zero_stats():
    cache = NullCache()
    cache.set("anything", b"value", ttl_seconds=60)
    assert cache.get("anything") is None
    assert cache.delete_prefix("any") == 0
    cache.clear()
    assert cache.stats == {"hits": 0, "misses": 0, "sets": 0, "deletes": 0}


def test_in_memory_cache_expires_entries():
    now = [100.0]
    cache = InMemoryCache(clock=lambda: now[0])
    cache.set(key := cache_key("GET", "/api/v1/products", "limit=10"), b"body", 5)
    assert cache.get(key) == b"body"
    now[0] += 6
    assert cache.get(key) is None
    assert cache.delete_prefix("GET|/api/v1/products") == 0


def test_invalidation_prefixes_cover_related_reads():
    assert cache_key("GET", "/api/v1/products", "limit=10") == (
        "GET|/api/v1/products|limit=10"
    )
    assert "GET|/api/v1/customers/7/cart" in invalidation_prefixes(
        "POST", "/api/v1/customers/7/cart/items"
    )
    assert "GET|/api/v1/products" in invalidation_prefixes(
        "PATCH", "/api/v1/products/3/stock"
    )
    assert "GET|/api/v1/orders/" in invalidation_prefixes(
        "POST", "/api/v1/orders/9/cancel"
    )
    assert invalidation_prefixes("GET", "/health") == []
    assert invalidation_prefixes("GET", "/docs") == []
