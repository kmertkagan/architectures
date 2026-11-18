"""Idempotent mutation behaviour at the API edge.

The middleware is part of ``create_app`` in this phase, so these tests use the
same real client as the rest of the API suite and inspect durable records with
the application's own session factory.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.composition import Application
from app.idempotency import IdempotencyRecordModel
from app.modules.customers.models import CustomerModel
from tests.helpers import add_cart_item, create_customer, create_product


@pytest.fixture()
def idem_client(client: TestClient) -> TestClient:
    return client


def test_same_key_same_body_replays_first_response(
    idem_client: TestClient, application: Application
):
    payload = {"name": "Ada Lovelace", "email": "ada@example.com"}
    headers = {"Idempotency-Key": "create-ada"}
    first = idem_client.post("/api/v1/customers", json=payload, headers=headers)
    second = idem_client.post("/api/v1/customers", json=payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json() == first.json()
    with application.new_session() as session:
        assert session.query(CustomerModel).count() == 1


def test_same_key_different_body_returns_409(idem_client: TestClient):
    headers = {"Idempotency-Key": "reused-key"}
    first = idem_client.post(
        "/api/v1/customers",
        json={"name": "Ada Lovelace", "email": "ada@example.com"},
        headers=headers,
    )
    assert first.status_code == 201

    conflict = idem_client.post(
        "/api/v1/customers",
        json={"name": "Grace Hopper", "email": "grace@example.com"},
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json() == {
        "error": {
            "code": "idempotency_conflict",
            "message": "Idempotency key was reused with a different request",
            "details": {"key": "reused-key"},
        }
    }


def test_declined_checkout_is_replayed_without_second_charge(
    idem_client: TestClient, fake_gateway
):
    customer = create_customer(idem_client)
    product = create_product(idem_client, stock_quantity=5)
    assert (
        add_cart_item(idem_client, customer["id"], product["id"], 1).status_code
        == 200
    )

    payload = {
        "payment": {
            "card_number": "4000000000000002",
            "card_holder": "Ada Lovelace",
        }
    }
    headers = {"Idempotency-Key": "declined-checkout"}
    url = f"/api/v1/customers/{customer['id']}/orders"
    first = idem_client.post(url, json=payload, headers=headers)
    assert first.status_code == 402
    assert len(fake_gateway.charges) == 1

    replay = idem_client.post(url, json=payload, headers=headers)
    assert replay.status_code == 402
    assert replay.json() == first.json()
    assert len(fake_gateway.charges) == 1


def test_get_requests_are_not_idempotency_cached(
    idem_client: TestClient, application: Application
):
    product = create_product(idem_client)
    headers = {"Idempotency-Key": "ignored-for-get"}
    url = f"/api/v1/products/{product['id']}"

    first = idem_client.get(url, headers=headers)
    second = idem_client.get(url, headers=headers)

    assert first.status_code == second.status_code == 200
    with application.new_session() as session:
        assert (
            session.query(IdempotencyRecordModel)
            .filter_by(key="ignored-for-get")
            .count()
            == 0
        )
