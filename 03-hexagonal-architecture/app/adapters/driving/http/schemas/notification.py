"""Notification response schema."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.core.domain.entities.notification import Notification
from app.core.domain.enums import NotificationStatus, NotificationType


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
    def from_entity(cls, notification: Notification) -> "NotificationRead":
        if notification.id is None:  # pragma: no cover
            raise ValueError("Cannot serialise an unsaved notification")
        return cls(
            id=notification.id,
            order_id=notification.order_id,
            type=notification.type,
            channel=notification.channel,
            recipient=notification.recipient.value,
            subject=notification.subject,
            body=notification.body,
            status=notification.status,
            created_at=notification.created_at,
        )
