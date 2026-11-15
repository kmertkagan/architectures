"""Notifications module persistence model."""

from __future__ import annotations

from sqlalchemy import Enum as SAEnum
from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.notifications.contract import (
    NotificationStatus,
    NotificationType,
)
from app.shared.database import Base, TimestampMixin


class NotificationModel(TimestampMixin, Base):
    __tablename__ = "notifications_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Plain IDs, not foreign keys: the customers and ordering modules own their
    # own tables and may not be coupled to this module's schema.
    customer_id: Mapped[int] = mapped_column(nullable=False, index=True)
    order_id: Mapped[int | None] = mapped_column(nullable=True)
    type: Mapped[NotificationType] = mapped_column(
        SAEnum(NotificationType, native_enum=False, length=32, validate_strings=True),
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(String(20), default="email", nullable=False)
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[NotificationStatus] = mapped_column(
        SAEnum(NotificationStatus, native_enum=False, length=32, validate_strings=True),
        default=NotificationStatus.SENT,
        nullable=False,
    )
