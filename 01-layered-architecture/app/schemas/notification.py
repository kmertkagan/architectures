"""Notification response DTO."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import NotificationStatus, NotificationType


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int | None
    type: NotificationType
    channel: str
    recipient: str
    subject: str
    body: str
    status: NotificationStatus
    created_at: datetime
