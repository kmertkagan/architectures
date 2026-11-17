"""Payments service tests: simulated charge, idempotency and refund."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import FakeClock, memory_setup


@pytest.fixture()
def client():
    from payment_service import schema
    from payment_service.main import create_app

    engine, factory = memory_setup(schema)
    app = create_app(
        session_factory=factory,
        clock=FakeClock(),
        init_database_on_startup=False,
    )
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def charge(client, *, order_id: int = 1, card_number: str = "4242424242424242"):
    return client.post(
        "/internal/payments/charge",
        json={
            "order_id": order_id,
            "amount_cents": 25980,
            "card_number": card_number,
            "card_holder": "Ada Lovelace",
            "order_reference": f"ORDER-{order_id}",
        },
    )


def test_charge_success_returns_a_provider_reference(client) -> None:
    response = charge(client)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "SUCCESS"
    assert body["provider"] == "simulated"
    assert body["provider_reference"].startswith("SIM-")
    assert body["amount"] == "259.80"


def test_charge_is_idempotent_per_order(client) -> None:
    first = charge(client).json()
    second = charge(client, card_number="4000000000000002").json()

    assert second["status"] == "SUCCESS"
    assert second["provider_reference"] == first["provider_reference"]


def test_declined_card_records_failed_payment(client) -> None:
    response = charge(client, card_number="4000000000000002")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "FAILED"
    assert body["failure_reason"] == "card_declined"
    assert body["provider_reference"] is None


def test_get_payment_and_missing_payment(client) -> None:
    charge(client)

    found = client.get("/internal/payments/orders/1")
    missing = client.get("/internal/payments/orders/999")

    assert found.status_code == 200
    assert found.json()["order_id"] == 1
    assert missing.status_code == 404
    assert missing.json()["error"]["details"]["resource"] == "payment for order"


def test_refund_is_idempotent_and_rejects_failed_payments(client) -> None:
    charge(client, order_id=1)

    refunded = client.post("/internal/payments/orders/1/refund")
    again = client.post("/internal/payments/orders/1/refund")

    charge(client, order_id=2, card_number="4000000000000002")
    failed_refund = client.post("/internal/payments/orders/2/refund")

    assert refunded.status_code == 200
    assert refunded.json()["status"] == "REFUNDED"
    assert again.json()["status"] == "REFUNDED"
    assert failed_refund.status_code == 409
    assert failed_refund.json()["error"]["details"]["reason"] == "invalid_payment_state"


def test_card_validation_rejects_non_digits(client) -> None:
    response = client.post(
        "/internal/payments/charge",
        json={
            "order_id": 1,
            "amount_cents": 100,
            "card_number": "not-a-card",
            "card_holder": "Ada",
            "order_reference": "ORDER-1",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_health_reports_the_service_name(client) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["service"] == "payments"
