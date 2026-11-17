"""HTTP schemas for the notifications service."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

from notification_service.domain import NotificationStatus, NotificationType
from notification_service.service import NotificationSnapshot

T = TypeVar("T")


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class OrderEmailRequest(BaseModel):
    order_id: int = Field(gt=0)
    customer_id: int = Field(gt=0)
    customer_name: str = Field(min_length=2, max_length=120)
    recipient: str = Field(min_length=3, max_length=320)
    amount_cents: int = Field(ge=0)
    refunded: bool = False


class NotificationRead(BaseModel):
    id: int
    order_id: int | None
    customer_id: int
    type: NotificationType
    channel: str
    recipient: str
    subject: str
    body: str
    status: NotificationStatus
    created_at: datetime

    @classmethod
    def from_snapshot(
        cls, notification: NotificationSnapshot
    ) -> "NotificationRead":
        return cls(
            id=notification.id,
            order_id=notification.order_id,
            customer_id=notification.customer_id,
            type=notification.type,
            channel=notification.channel,
            recipient=notification.recipient,
            subject=notification.subject,
            body=notification.body,
            status=notification.status,
            created_at=notification.created_at,
        )
