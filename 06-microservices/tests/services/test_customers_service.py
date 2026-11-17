"""Customers service HTTP tests, including the error envelope."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import FakeClock, memory_setup


@pytest.fixture()
def client():
    from customer_service import schema
    from customer_service.main import create_app

    engine, factory = memory_setup(schema)
    app = create_app(
        session_factory=factory,
        clock=FakeClock(),
        init_database_on_startup=False,
    )
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def test_create_customer_returns_201_and_normalizes_email(client) -> None:
    response = client.post(
        "/api/v1/customers",
        json={
            "name": "Ada Lovelace",
            "email": "Ada@Example.com",
            "phone": "+90 555 000 0000",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["email"] == "ada@example.com"
    assert body["phone"] == "+90 555 000 0000"


def test_duplicate_email_is_a_409_conflict(client) -> None:
    client.post(
        "/api/v1/customers",
        json={"name": "Ada", "email": "ada@example.com"},
    )

    response = client.post(
        "/api/v1/customers",
        json={"name": "Another Ada", "email": "ADA@example.com"},
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "conflict"
    assert error["details"]["reason"] == "email_already_exists"


def test_get_customer_and_missing_customer(client) -> None:
    created = client.post(
        "/api/v1/customers",
        json={"name": "Ada", "email": "ada@example.com"},
    ).json()

    found = client.get(f"/api/v1/customers/{created['id']}")
    missing = client.get("/api/v1/customers/999")

    assert found.status_code == 200
    assert found.json()["name"] == "Ada"
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert missing.json()["error"]["details"]["resource"] == "customer"


def test_update_customer_fields_and_conflicts(client) -> None:
    client.post(
        "/api/v1/customers",
        json={"name": "Ada", "email": "ada@example.com"},
    )
    client.post(
        "/api/v1/customers",
        json={"name": "Grace", "email": "grace@example.com"},
    )

    renamed = client.patch(
        "/api/v1/customers/1", json={"name": "Ada Lovelace", "phone": "555"}
    )
    duplicate = client.patch(
        "/api/v1/customers/1", json={"email": "grace@example.com"}
    )

    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Ada Lovelace"
    assert renamed.json()["phone"] == "555"
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["details"]["reason"] == "email_already_exists"


def test_update_validation_errors(client) -> None:
    client.post(
        "/api/v1/customers",
        json={"name": "Ada", "email": "ada@example.com"},
    )

    empty = client.patch("/api/v1/customers/1", json={})
    null_name = client.patch("/api/v1/customers/1", json={"name": None})
    bad_email = client.post(
        "/api/v1/customers",
        json={"name": "Bad", "email": "not-an-email"},
    )

    for response in (empty, null_name, bad_email):
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


def test_health_reports_the_service_name(client) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["service"] == "customers"
    assert response.json()["database"] == "ok"
