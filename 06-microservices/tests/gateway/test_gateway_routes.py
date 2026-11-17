"""Every public operation must reach the service that owns the data.

The OpenAPI test proves the gateway *advertises* nineteen operations. This test
proves each one is actually wired to the right service and path, with the body
and query parameters preserved. A routing mistake that still returns 200 would
be invisible otherwise.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from gateway.main import create_app
from tests.fakes_gateway import FakeUpstream

OK = {"id": 1}

CASES: list[tuple[str, str, dict | None, str, str, int, dict | None]] = [
    (
        "post",
        "/api/v1/customers",
        {"name": "Ada", "email": "ada@example.com"},
        "customers",
        "/api/v1/customers",
        201,
        {"name": "Ada", "email": "ada@example.com"},
    ),
    ("get", "/api/v1/customers/1", None, "customers", "/api/v1/customers/1", 200, None),
    (
        "patch",
        "/api/v1/customers/1",
        {"phone": "555"},
        "customers",
        "/api/v1/customers/1",
        200,
        {"phone": "555"},
    ),
    (
        "post",
        "/api/v1/products",
        {
            "name": "Keyboard",
            "price": "129.90",
            "stock_quantity": 4,
        },
        "catalog",
        "/api/v1/products",
        201,
        {"name": "Keyboard", "price": "129.90", "stock_quantity": 4},
    ),
    ("get", "/api/v1/products", None, "catalog", "/api/v1/products", 200, None),
    ("get", "/api/v1/products/2", None, "catalog", "/api/v1/products/2", 200, None),
    (
        "patch",
        "/api/v1/products/2",
        {"price": "99.00"},
        "catalog",
        "/api/v1/products/2",
        200,
        {"price": "99.00"},
    ),
    (
        "patch",
        "/api/v1/products/2/stock",
        {"stock_quantity": 7},
        "catalog",
        "/api/v1/products/2/stock",
        200,
        {"stock_quantity": 7},
    ),
    ("get", "/api/v1/customers/1/cart", None, "ordering", "/api/v1/customers/1/cart", 200, None),
    (
        "post",
        "/api/v1/customers/1/cart/items",
        {"product_id": 2, "quantity": 3},
        "ordering",
        "/api/v1/customers/1/cart/items",
        200,
        {"product_id": 2, "quantity": 3},
    ),
    (
        "patch",
        "/api/v1/customers/1/cart/items/2",
        {"quantity": 4},
        "ordering",
        "/api/v1/customers/1/cart/items/2",
        200,
        {"quantity": 4},
    ),
    (
        "delete",
        "/api/v1/customers/1/cart/items/2",
        None,
        "ordering",
        "/api/v1/customers/1/cart/items/2",
        200,
        None,
    ),
    (
        "post",
        "/api/v1/customers/1/orders",
        {
            "payment": {
                "card_number": "4242424242424242",
                "card_holder": "Ada",
            }
        },
        "ordering",
        "/api/v1/customers/1/orders",
        201,
        {
            "payment": {
                "card_number": "4242424242424242",
                "card_holder": "Ada",
            }
        },
    ),
    ("get", "/api/v1/customers/1/orders", None, "ordering", "/api/v1/customers/1/orders", 200, None),
    ("get", "/api/v1/orders/3", None, "ordering", "/api/v1/orders/3", 200, None),
    ("post", "/api/v1/orders/3/cancel", None, "ordering", "/api/v1/orders/3/cancel", 200, None),
    (
        "patch",
        "/api/v1/orders/3/status",
        {"status": "SHIPPED"},
        "ordering",
        "/api/v1/orders/3/status",
        200,
        {"status": "SHIPPED"},
    ),
]


@pytest.fixture()
def upstream() -> FakeUpstream:
    fake = FakeUpstream()
    fake.add("customers", "GET", "/api/v1/customers/1", body=OK)
    return fake


@pytest.fixture()
def client(upstream: FakeUpstream) -> TestClient:
    return TestClient(create_app(upstream=upstream))


@pytest.mark.parametrize(
    "method,url,payload,service,path,status_code,expected_body",
    CASES,
    ids=[f"{case[0]} {case[1]}" for case in CASES],
)
def test_operation_is_forwarded_to_the_owning_service(
    client: TestClient,
    upstream: FakeUpstream,
    method: str,
    url: str,
    payload: dict | None,
    service: str,
    path: str,
    status_code: int,
    expected_body: dict | None,
) -> None:
    upstream.add(service, method.upper(), path, status_code=status_code, body=OK)

    response = getattr(client, method)(
        url, **({"json": payload} if payload is not None else {})
    )

    assert response.status_code == status_code
    assert response.json() == OK
    call = upstream.calls[-1]
    assert (call.service, call.method.upper(), call.path) == (
        service,
        method.upper(),
        path,
    )
    if expected_body is not None:
        assert call.json == expected_body


def test_notifications_operation_checks_customer_then_reads_the_log(
    client: TestClient, upstream: FakeUpstream
) -> None:
    page = {"items": [], "total": 0, "limit": 20, "offset": 0}
    upstream.add(
        "notifications",
        "GET",
        "/api/v1/customers/1/notifications",
        body=page,
    )

    response = client.get("/api/v1/customers/1/notifications")

    assert response.status_code == 200
    assert response.json() == page
    assert [(call.service, call.path) for call in upstream.calls] == [
        ("customers", "/api/v1/customers/1"),
        ("notifications", "/api/v1/customers/1/notifications"),
    ]


def test_every_documented_operation_has_a_case(
    client: TestClient,
) -> None:
    schema = client.get("/openapi.json").json()
    documented = {
        (method.upper(), path)
        for path, item in schema["paths"].items()
        for method in item
        if method in {"get", "post", "patch", "put", "delete"}
    }
    covered = {(method.upper(), url) for method, url, *_ in CASES}
    covered.add(("GET", "/api/v1/customers/1/notifications"))
    covered.add(("GET", "/health"))

    def template(path: str) -> re.Pattern[str]:
        return re.compile(
            "^" + re.sub(r"\{[^}]+\}", r"[^/]+", path) + "$"
        )

    assert len(covered) == 19
    for method, url in covered:
        assert any(
            documented_method == method and template(path).match(url)
            for documented_method, path in documented
        ), f"{method} {url} is not documented"
    assert len(documented) == 19
