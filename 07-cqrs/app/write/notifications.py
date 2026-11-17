"""Simulated email composition for the write side.

The message is composed from facts the checkout command already has. Nothing
is sent over a network; the record is stored in the write database and then
projected into the read model. Keeping composition pure makes the email text
easy to assert in tests.
"""

from __future__ import annotations

from datetime import datetime

from app.contracts import NotificationStatus, NotificationType
from app.shared.money import Money
from app.write.domain import Notification

FOOTER = "This is a simulated email from the CQRS lab."


def order_created_email(
    *,
    customer_id: int,
    customer_name: str,
    recipient: str,
    order_id: int,
    amount_cents: int,
    now: datetime,
) -> Notification:
    subject = f"Your order #{order_id} is confirmed"
    body = (
        f"Hello {customer_name},\n\n"
        f"Your order #{order_id} has been confirmed.\n"
        f"Total charged: {Money.from_cents(amount_cents).format()}\n\n"
        f"{FOOTER}"
    )
    return _notification(
        customer_id=customer_id,
        order_id=order_id,
        type=NotificationType.ORDER_CREATED,
        recipient=recipient,
        subject=subject,
        body=body,
        now=now,
    )


def order_cancelled_email(
    *,
    customer_id: int,
    customer_name: str,
    recipient: str,
    order_id: int,
    amount_cents: int,
    now: datetime,
) -> Notification:
    subject = f"Your order #{order_id} has been cancelled"
    body = (
        f"Hello {customer_name},\n\n"
        f"Your order #{order_id} has been cancelled.\n"
        f"Refunded amount: {Money.from_cents(amount_cents).format()}\n\n"
        f"{FOOTER}"
    )
    return _notification(
        customer_id=customer_id,
        order_id=order_id,
        type=NotificationType.ORDER_CANCELLED,
        recipient=recipient,
        subject=subject,
        body=body,
        now=now,
    )


def _notification(
    *,
    customer_id: int,
    order_id: int | None,
    type: NotificationType,
    recipient: str,
    subject: str,
    body: str,
    now: datetime,
) -> Notification:
    return Notification(
        id=None,
        customer_id=customer_id,
        order_id=order_id,
        type=type,
        channel="email",
        recipient=recipient,
        subject=subject,
        body=body,
        status=NotificationStatus.SENT,
        created_at=now,
    )
