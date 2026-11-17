"""Notifications application service.

No network call happens here. The ordering service calls the internal endpoint
after its own database commit, and this service writes a simulated e-mail record
in its own database. The ordering transaction and the notification transaction
are separate on purpose.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from notification_service.clock import Clock
from notification_service.domain import (
    Notification,
    NotificationStatus,
    NotificationType,
    PageResult,
)
from notification_service.repository import NotificationRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class OrderEmail:
    order_id: int
    customer_id: int
    customer_name: str
    recipient: str
    amount_cents: int


@dataclass(frozen=True, slots=True)
class NotificationSnapshot:
    id: int
    customer_id: int
    order_id: int | None
    type: NotificationType
    channel: str
    recipient: str
    subject: str
    body: str
    status: NotificationStatus
    created_at: datetime


class NotificationService:
    def __init__(self, repository: NotificationRepository, clock: Clock) -> None:
        self.repository = repository
        self.clock = clock

    def send_order_created(self, email: OrderEmail) -> NotificationSnapshot:
        return self._record(email, NotificationType.ORDER_CREATED)

    def send_order_cancelled(self, email: OrderEmail) -> NotificationSnapshot:
        return self._record(email, NotificationType.ORDER_CANCELLED)

    def list_for_customer(
        self, customer_id: int, *, limit: int, offset: int
    ) -> PageResult[NotificationSnapshot]:
        page = self.repository.list_by_customer(
            customer_id, limit=limit, offset=offset
        )
        return PageResult(
            items=[self._snapshot(item) for item in page.items],
            total=page.total,
        )

    def _record(self, email: OrderEmail, kind: NotificationType) -> NotificationSnapshot:
        amount = f"{email.amount_cents // 100}.{email.amount_cents % 100:02d}"
        if kind == NotificationType.ORDER_CREATED:
            subject = f"Your order #{email.order_id} is confirmed"
            body = (
                f"Hello {email.customer_name},\n\n"
                f"Your order #{email.order_id} has been confirmed.\n"
                f"Total charged: {amount}\n\n"
                "This is a simulated email from the microservices lab."
            )
        else:
            subject = f"Your order #{email.order_id} has been cancelled"
            body = (
                f"Hello {email.customer_name},\n\n"
                f"Your order #{email.order_id} has been cancelled.\n"
                f"Refunded amount: {amount}\n\n"
                "This is a simulated email from the microservices lab."
            )

        logger.info("Simulated email to %s: %s", email.recipient, subject)
        notification = Notification(
            id=None,
            customer_id=email.customer_id,
            order_id=email.order_id,
            type=kind,
            channel="email",
            recipient=email.recipient,
            subject=subject,
            body=body,
            status=NotificationStatus.SENT,
            created_at=self.clock.now(),
        )
        self.repository.add(notification)
        return self._snapshot(notification)

    @staticmethod
    def _snapshot(notification: Notification) -> NotificationSnapshot:
        if notification.id is None:  # pragma: no cover
            raise ValueError("Cannot snapshot an unsaved notification")
        return NotificationSnapshot(
            id=notification.id,
            customer_id=notification.customer_id,
            order_id=notification.order_id,
            type=notification.type,
            channel=notification.channel,
            recipient=notification.recipient,
            subject=notification.subject,
            body=notification.body,
            status=notification.status,
            created_at=notification.created_at,
        )
