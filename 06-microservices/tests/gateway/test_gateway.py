"""Gateway tests: the public contract, validation and faithful forwarding."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from gateway.main import create_app
from tests.fakes_gateway import FakeUpstream

EXPECTED_OPERATIONS = {
    ("/api/v1/customers", "post"),
    ("/api/v1/customers/{customer_id}", "get"),
    ("/api/v1/customers/{customer_id}", "patch"),
    ("/api/v1/products", "post"),
    ("/api/v1/products", "get"),
    ("/api/v1/products/{product_id}", "get"),
    ("/api/v1/products/{product_id}", "patch"),
    ("/api/v1/products/{product_id}/stock", "patch"),
    ("/api/v1/customers/{customer_id}/cart", "get"),
    ("/api/v1/customers/{customer_id}/cart/items", "post"),
    ("/api/v1/customers/{customer_id}/cart/items/{product_id}", "patch"),
    ("/api/v1/customers/{customer_id}/cart/items/{product_id}", "delete"),
    ("/api/v1/customers/{customer_id}/orders", "post"),
    ("/api/v1/customers/{customer_id}/orders", "get"),
    ("/api/v1/orders/{order_id}", "get"),
    ("/api/v1/orders/{order_id}/cancel", "post"),
    ("/api/v1/orders/{order_id}/status", "patch"),
    ("/api/v1/customers/{customer_id}/notifications", "get"),
    ("/health", "get"),
}


@pytest.fixture()
def upstream() -> FakeUpstream:
    return FakeUpstream()


@pytest.fixture()
def client(upstream: FakeUpstream):
    app = create_app(upstream=upstream)
    with TestClient(app) as test_client:
        yield test_client


def _operations(client: TestClient) -> set[tuple[str, str]]:
    schema = client.get("/openapi.json").json()
    return {
        (path, method)
        for path, item in schema["paths"].items()
        for method in item
        if method in {"get", "post", "patch", "put", "delete"}
    }


def test_openapi_exposes_exactly_nineteen_operations(client: TestClient) -> None:
    operations = _operations(client)

    assert len(operations) == 19
    assert operations == EXPECTED_OPERATIONS


def test_openapi_documents_the_payment_decline(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    checkout = schema["paths"]["/api/v1/customers/{customer_id}/orders"]["post"]

    assert "402" in checkout["responses"]


def test_get_customer_is_forwarded_with_status_and_body(
    client: TestClient, upstream: FakeUpstream
) -> None:
    upstream.add(
        "customers",
        "GET",
        "/api/v1/customers/7",
        body={"id": 7, "name": "Ada", "email": "ada@example.com"},
    )

    response = client.get("/api/v1/customers/7")

    assert response.status_code == 200
    assert response.json()["name"] == "Ada"
    assert upstream.calls[0].service == "customers"
    assert upstream.calls[0].path == "/api/v1/customers/7"


def test_create_customer_is_validated_before_forwarding(
    client: TestClient, upstream: FakeUpstream
) -> None:
    response = client.post(
        "/api/v1/customers", json={"name": "Ada", "email": "not-an-email"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert upstream.calls == []


def test_patch_forwards_only_the_fields_the_client_sent(
    client: TestClient, upstream: FakeUpstream
) -> None:
    upstream.add(
        "customers", "PATCH", "/api/v1/customers/1", body={"id": 1}
    )

    response = client.patch("/api/v1/customers/1", json={"phone": "555"})

    assert response.status_code == 200
    assert upstream.calls[0].json == {"phone": "555"}


def test_upstream_404_is_passed_through_untouched(
    client: TestClient, upstream: FakeUpstream
) -> None:
    envelope = {
        "error": {
            "code": "not_found",
            "message": "Customer 9 was not found",
            "details": {"resource": "customer", "id": 9},
        }
    }
    upstream.add(
        "customers",
        "GET",
        "/api/v1/customers/9",
        status_code=404,
        body=envelope,
    )

    response = client.get("/api/v1/customers/9")

    assert response.status_code == 404
    assert response.json() == envelope


def test_unreachable_service_becomes_502(
    client: TestClient, upstream: FakeUpstream
) -> None:
    upstream.unavailable.add("catalog")

    response = client.get("/api/v1/products/1")

    assert response.status_code == 502
    body = response.json()["error"]
    assert body["code"] == "upstream_unavailable"
    assert body["details"]["service"] == "catalog"


def test_notifications_check_the_customer_first(
    client: TestClient, upstream: FakeUpstream
) -> None:
    upstream.add(
        "customers",
        "GET",
        "/api/v1/customers/1",
        body={"id": 1, "name": "Ada", "email": "ada@example.com"},
    )
    upstream.add(
        "notifications",
        "GET",
        "/api/v1/customers/1/notifications",
        body={"items": [], "total": 0, "limit": 20, "offset": 0},
    )

    response = client.get(
        "/api/v1/customers/1/notifications", params={"limit": 5}
    )

    assert response.status_code == 200
    assert [call.service for call in upstream.calls] == [
        "customers",
        "notifications",
    ]
    assert upstream.calls[1].params == {"limit": 5, "offset": 0}


def test_notifications_stop_when_the_customer_is_missing(
    client: TestClient, upstream: FakeUpstream
) -> None:
    envelope = {"error": {"code": "not_found", "message": "missing"}}
    upstream.add(
        "customers",
        "GET",
        "/api/v1/customers/9",
        status_code=404,
        body=envelope,
    )

    response = client.get("/api/v1/customers/9/notifications")

    assert response.status_code == 404
    assert [call.service for call in upstream.calls] == ["customers"]


def test_product_list_forwards_query_parameters(
    client: TestClient, upstream: FakeUpstream
) -> None:
    upstream.add(
        "catalog",
        "GET",
        "/api/v1/products",
        body={"items": [], "total": 0, "limit": 20, "offset": 0},
    )

    client.get(
        "/api/v1/products",
        params={"limit": 5, "offset": 10, "search": "key", "is_active": "true"},
    )

    assert upstream.calls[0].params == {
        "limit": 5,
        "offset": 10,
        "search": "key",
        "is_active": True,
    }


def test_declined_checkout_keeps_the_upstream_status_and_body(
    client: TestClient, upstream: FakeUpstream
) -> None:
    envelope = {
        "error": {
            "code": "payment_declined",
            "message": "Payment was declined",
            "details": {"order_id": 3, "reason": "card_declined"},
        }
    }
    upstream.add(
        "ordering",
        "POST",
        "/api/v1/customers/1/orders",
        status_code=402,
        body=envelope,
    )

    response = client.post(
        "/api/v1/customers/1/orders",
        json={
            "payment": {
                "card_number": "4000000000000002",
                "card_holder": "Ada",
            }
        },
    )

    assert response.status_code == 402
    assert response.json() == envelope


def test_unknown_path_uses_the_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_health_is_local(client: TestClient, upstream: FakeUpstream) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "gateway"}
    assert upstream.calls == []
