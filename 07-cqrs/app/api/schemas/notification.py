"""Notification response schema."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.contracts import (
    NotificationStatus,
    NotificationType,
    NotificationView,
)


class NotificationRead(BaseModel):
    id: int
    order_id: int | None
    type: NotificationType
    channel: str
    recipient: str
    subject: str
    body: str
    status: NotificationStatus
    created_at: datetime

    @classmethod
    def from_view(cls, notification: NotificationView) -> "NotificationRead":
        return cls(
            id=notification.id,
            order_id=notification.order_id,
            type=notification.type,
            channel=notification.channel,
            recipient=notification.recipient,
            subject=notification.subject,
            body=notification.body,
            status=notification.status,
            created_at=notification.created_at,
        )
