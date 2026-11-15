"""Simulated email adapter.

The adapter composes the message and returns a Notification entity. The use
case records that entity in the same transaction as the order, which keeps the
lab inspectable through GET /customers/{id}/notifications. A real adapter would
perform network I/O instead, and the docs explain why that needs an outbox.
"""

from __future__ import annotations

import logging

from app.core.ports.driven import Clock
from app.core.domain.entities.customer import Customer
from app.core.domain.entities.notification import Notification
from app.core.domain.entities.order import Order
from app.core.domain.enums import NotificationStatus, NotificationType

logger = logging.getLogger(__name__)


class SimulatedEmailSender:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock

    def send_order_created(self, *, customer: Customer, order: Order) -> Notification:
        subject = f"Your order #{order.id} is confirmed"
        body = (
            f"Hello {customer.name},\n\n"
            f"Your order #{order.id} has been confirmed.\n"
            f"Total charged: {order.total.format()}\n\n"
            "This is a simulated email from the hexagonal architecture lab."
        )
        return self._record(
            customer=customer,
            order=order,
            notification_type=NotificationType.ORDER_CREATED,
            subject=subject,
            body=body,
        )

    def send_order_cancelled(
        self, *, customer: Customer, order: Order
    ) -> Notification:
        subject = f"Your order #{order.id} has been cancelled"
        body = (
            f"Hello {customer.name},\n\n"
            f"Your order #{order.id} has been cancelled.\n"
            f"Refunded amount: {order.total.format()}\n\n"
            "This is a simulated email from the hexagonal architecture lab."
        )
        return self._record(
            customer=customer,
            order=order,
            notification_type=NotificationType.ORDER_CANCELLED,
            subject=subject,
            body=body,
        )

    def _record(
        self,
        *,
        customer: Customer,
        order: Order,
        notification_type: NotificationType,
        subject: str,
        body: str,
    ) -> Notification:
        logger.info("Simulated email to %s: %s", customer.email.value, subject)
        return Notification(
            id=None,
            customer_id=customer.id or 0,
            order_id=order.id,
            type=notification_type,
            channel="email",
            recipient=customer.email,
            subject=subject,
            body=body,
            status=NotificationStatus.SENT,
            created_at=self.clock.now(),
        )
