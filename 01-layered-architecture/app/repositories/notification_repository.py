"""Persistence queries for simulated notifications."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.notification import Notification


class NotificationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, notification: Notification) -> None:
        self.db.add(notification)

    def list_by_customer(
        self, customer_id: int, *, limit: int, offset: int
    ) -> tuple[list[Notification], int]:
        base = select(Notification).where(Notification.customer_id == customer_id)
        total = self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        items = list(
            self.db.scalars(
                base.order_by(Notification.created_at.desc(), Notification.id.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return items, int(total)
