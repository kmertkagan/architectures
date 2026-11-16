"""Notifications module service: simulated email with an inspectable record.

No network call happens here. The module composes the message and stores it in
the transaction owned by its caller. In production the caller is the event
consumer adapter (``app.adapters.notification_events``), which opens a fresh
session after the order transaction has committed. The service itself still
never commits.
"""

from __future__ import annotations

import logging

from app.modules.notifications.contract import (
    NotificationSnapshot,
    NotificationStatus,
    NotificationType,
    Notifications,
    OrderEmail,
)
from app.modules.notifications.domain import Notification
from app.modules.notifications.repository import NotificationRepository
from app.shared.clock import Clock
from app.shared.money import Money
from app.shared.pagination import PageResult

logger = logging.getLogger(__name__)


class NotificationService(Notifications):
    def __init__(self, repository: NotificationRepository, clock: Clock) -> None:
        self.repository = repository
        self.clock = clock

    def send_order_created(self, email: OrderEmail) -> None:
        self._record(email, NotificationType.ORDER_CREATED)

    def send_order_cancelled(self, email: OrderEmail) -> None:
        self._record(email, NotificationType.ORDER_CANCELLED)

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

    def _record(self, email: OrderEmail, kind: NotificationType) -> None:
        amount = Money.from_cents(email.amount_cents).format()
        if kind == NotificationType.ORDER_CREATED:
            subject = f"Your order #{email.order_id} is confirmed"
            body = (
                f"Hello {email.customer_name},\n\n"
                f"Your order #{email.order_id} has been confirmed.\n"
                f"Total charged: {amount}\n\n"
                "This is a simulated email from the event-driven lab."
            )
        else:
            subject = f"Your order #{email.order_id} has been cancelled"
            body = (
                f"Hello {email.customer_name},\n\n"
                f"Your order #{email.order_id} has been cancelled.\n"
                f"Refunded amount: {amount}\n\n"
                "This is a simulated email from the event-driven lab."
            )

        logger.info("Simulated email to %s: %s", email.recipient, subject)
        self.repository.add(
            Notification(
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
        )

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
