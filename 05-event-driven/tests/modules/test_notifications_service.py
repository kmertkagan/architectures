"""Notifications module tests through its public contract."""

from __future__ import annotations

from app.modules.notifications.contract import (
    NotificationType,
    OrderEmail,
)


def _email(kind: NotificationType) -> OrderEmail:
    return OrderEmail(
        kind=kind,
        customer_id=1,
        customer_name="Ada Lovelace",
        recipient="ada@example.com",
        order_id=42,
        amount_cents=25980,
    )


def test_order_created_notification_is_recorded(scope) -> None:
    scope.notifications.send_order_created(
        _email(NotificationType.ORDER_CREATED)
    )

    page = scope.notifications.list_for_customer(1, limit=10, offset=0)
    assert page.total == 1
    notification = page.items[0]
    assert notification.type == NotificationType.ORDER_CREATED
    assert notification.recipient == "ada@example.com"
    assert notification.order_id == 42
    assert notification.subject == "Your order #42 is confirmed"
    assert "Total charged: 259.80" in notification.body
    assert notification.status.value == "SENT"


def test_order_cancelled_notification_is_recorded(scope) -> None:
    scope.notifications.send_order_cancelled(
        _email(NotificationType.ORDER_CANCELLED)
    )

    page = scope.notifications.list_for_customer(1, limit=10, offset=0)
    notification = page.items[0]
    assert notification.type == NotificationType.ORDER_CANCELLED
    assert "has been cancelled" in notification.subject
    assert "Refunded amount: 259.80" in notification.body


def test_list_is_scoped_to_customer_and_paginated(scope) -> None:
    for _ in range(3):
        scope.notifications.send_order_created(
            _email(NotificationType.ORDER_CREATED)
        )
    other = OrderEmail(
        kind=NotificationType.ORDER_CREATED,
        customer_id=2,
        customer_name="Grace",
        recipient="grace@example.com",
        order_id=43,
        amount_cents=1000,
    )
    scope.notifications.send_order_created(other)

    page = scope.notifications.list_for_customer(1, limit=2, offset=1)
    assert page.total == 3
    assert len(page.items) == 2

    assert scope.notifications.list_for_customer(99, limit=10, offset=0).total == 0


def test_service_satisfies_its_contract(scope) -> None:
    from app.modules.notifications.contract import Notifications

    assert isinstance(scope.notifications, Notifications)
