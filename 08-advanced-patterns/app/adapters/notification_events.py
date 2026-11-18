"""Notification consumer: the bridge from broker messages to module records.

This adapter is deliberately outside the notifications module. The module keeps
its rule "services never commit"; the consumer owns the *consumer* transaction,
which is a different boundary from the request transaction.

The flow is:

    event -> fresh session -> NotificationService -> commit -> broker ack

A handler exception leaves the session uncommitted (rolled back on close) and
lets the broker nack the message. The idempotency marker is written in the *same*
transaction as the notification: a redelivered event cannot create a duplicate
email, and a failed commit cannot leave a marker without its notification.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.messaging.events import IntegrationEvent, OrderCancelled, OrderPlaced
from app.messaging.models import ProcessedEventRepository
from app.modules.notifications.contract import NotificationType, OrderEmail
from app.modules.notifications.repository import NotificationRepository
from app.modules.notifications.service import NotificationService
from app.shared.clock import Clock

logger = logging.getLogger(__name__)

CONSUMER_NAME = "notifications"


class NotificationEventConsumer:
    """Callable handler for ``OrderPlaced`` and ``OrderCancelled``."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        clock: Clock,
    ) -> None:
        self.session_factory = session_factory
        self.clock = clock

    def __call__(self, event: IntegrationEvent) -> None:
        if isinstance(event, OrderPlaced):
            email = OrderEmail(
                kind=NotificationType.ORDER_CREATED,
                customer_id=event.customer_id,
                customer_name=event.customer_name,
                recipient=event.recipient,
                order_id=event.order_id,
                amount_cents=event.amount_cents,
            )
            sender = "send_order_created"
        elif isinstance(event, OrderCancelled):
            email = OrderEmail(
                kind=NotificationType.ORDER_CANCELLED,
                customer_id=event.customer_id,
                customer_name=event.customer_name,
                recipient=event.recipient,
                order_id=event.order_id,
                amount_cents=event.amount_cents,
            )
            sender = "send_order_cancelled"
        else:  # pragma: no cover - the bus only routes known events today
            logger.warning("Ignoring unsupported event %r", event)
            return

        with self.session_factory() as session:
            processed = ProcessedEventRepository(session)
            if processed.exists(event.event_id, CONSUMER_NAME):
                logger.info(
                    "Skipping duplicate event_id=%s for consumer %s",
                    event.event_id,
                    CONSUMER_NAME,
                )
                return

            service = NotificationService(
                NotificationRepository(session), self.clock
            )
            getattr(service, sender)(email)
            processed.add(event.event_id, CONSUMER_NAME, self.clock.now())
            session.commit()

        logger.info(
            "Consumer recorded %s for order %s (event_id=%s)",
            email.kind.value,
            email.order_id,
            event.event_id,
        )


__all__ = ["NotificationEventConsumer"]
