"""Builds and records simulated emails."""

import logging

from app.models.customer import Customer
from app.models.enums import NotificationStatus, NotificationType
from app.models.notification import Notification
from app.models.order import Order
from app.money import format_cents
from app.repositories.customer_repository import CustomerRepository
from app.repositories.notification_repository import NotificationRepository
from app.services.exceptions import NotFoundError

logger = logging.getLogger(__name__)


class NotificationService:
    """The "sending" is a database row plus a log line, which makes the
    simulation inspectable through GET /customers/{id}/notifications.

    It deliberately does not commit: it participates in the caller's
    transaction so the order and its notification succeed or fail together.
    """

    def __init__(
        self,
        notifications: NotificationRepository,
        customers: CustomerRepository,
    ) -> None:
        self.notifications = notifications
        self.customers = customers

    def list_for_customer(
        self, customer_id: int, *, limit: int, offset: int
    ) -> tuple[list[Notification], int]:
        if self.customers.get(customer_id) is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return self.notifications.list_by_customer(
            customer_id, limit=limit, offset=offset
        )

    def notify_order_created(self, *, customer: Customer, order: Order) -> Notification:
        subject = f"Your order #{order.id} is confirmed"
        body = (
            f"Hello {customer.name},\n\n"
            f"Your order #{order.id} has been confirmed.\n"
            f"Total charged: {format_cents(order.total_cents)}\n\n"
            "This is a simulated email from the layered architecture lab."
        )
        return self._record(
            customer=customer,
            order=order,
            notification_type=NotificationType.ORDER_CREATED,
            subject=subject,
            body=body,
        )

    def notify_order_cancelled(self, *, customer: Customer, order: Order) -> Notification:
        subject = f"Your order #{order.id} has been cancelled"
        body = (
            f"Hello {customer.name},\n\n"
            f"Your order #{order.id} has been cancelled.\n"
            f"Refunded amount: {format_cents(order.total_cents)}\n\n"
            "This is a simulated email from the layered architecture lab."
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
        notification = Notification(
            customer_id=customer.id,
            order_id=order.id,
            type=notification_type,
            channel="email",
            recipient=customer.email,
            subject=subject,
            body=body,
            status=NotificationStatus.SENT,
        )
        self.notifications.add(notification)
        logger.info("Simulated email to %s: %s", customer.email, subject)
        return notification
