"""Notification entity: the inspectable form of a simulated email."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.modules.notifications.contract import NotificationStatus, NotificationType


@dataclass(slots=True)
class Notification:
    id: int | None
    customer_id: int
    order_id: int | None
    type: NotificationType
    channel: str
    recipient: str
    subject: str
    body: str
    status: NotificationStatus
    created_at: datetime
