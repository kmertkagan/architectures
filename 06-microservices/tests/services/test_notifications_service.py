"""Notifications service tests: composed messages and the internal write path."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import FakeClock, memory_setup


@pytest.fixture()
def client():
    from notification_service import schema
    from notification_service.main import create_app

    engine, factory = memory_setup(schema)
    app = create_app(
        session_factory=factory,
        clock=FakeClock(),
        init_database_on_startup=False,
    )
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def email_payload(order_id: int = 1):
    return {
        "order_id": order_id,
        "customer_id": 1,
        "customer_name": "Ada Lovelace",
        "recipient": "ada@example.com",
        "amount_cents": 25980,
    }


def test_order_placed_writes_a_simulated_email(client) -> None:
    response = client.post(
        "/internal/notifications/order-placed", json=email_payload()
    )

    assert response.status_code == 201
    body = response.json()
    assert body["type"] == "ORDER_CREATED"
    assert body["status"] == "SENT"
    assert body["subject"] == "Your order #1 is confirmed"
    assert "Total charged: 259.80" in body["body"]
    assert "microservices lab" in body["body"]


def test_order_cancelled_writes_a_refund_message(client) -> None:
    response = client.post(
        "/internal/notifications/order-cancelled", json=email_payload(2)
    )

    assert response.status_code == 201
    body = response.json()
    assert body["type"] == "ORDER_CANCELLED"
    assert "has been cancelled" in body["subject"]
    assert "Refunded amount: 259.80" in body["body"]


def test_notifications_are_listed_newest_first(client) -> None:
    client.post("/internal/notifications/order-placed", json=email_payload(1))
    client.post("/internal/notifications/order-cancelled", json=email_payload(2))

    page = client.get("/api/v1/customers/1/notifications").json()
    limited = client.get(
        "/api/v1/customers/1/notifications", params={"limit": 1}
    ).json()

    assert page["total"] == 2
    assert [item["order_id"] for item in page["items"]] == [2, 1]
    assert limited["total"] == 2
    assert len(limited["items"]) == 1
    assert limited["items"][0]["order_id"] == 2


def test_unknown_customer_has_no_notifications(client) -> None:
    response = client.get("/api/v1/customers/999/notifications")

    assert response.status_code == 200
    assert response.json()["total"] == 0


def test_internal_request_validation(client) -> None:
    response = client.post(
        "/internal/notifications/order-placed",
        json={"order_id": 1},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_health_reports_the_service_name(client) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["service"] == "notifications"
