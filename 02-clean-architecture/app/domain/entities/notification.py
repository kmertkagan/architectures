"""Notification entity: the inspectable form of a simulated email."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.domain.enums import NotificationStatus, NotificationType
from app.domain.value_objects import Email


@dataclass(slots=True)
class Notification:
    id: int | None
    customer_id: int
    order_id: int | None
    type: NotificationType
    channel: str
    recipient: Email
    subject: str
    body: str
    status: NotificationStatus
    created_at: datetime
