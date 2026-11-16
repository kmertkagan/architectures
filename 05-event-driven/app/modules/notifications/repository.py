"""Notifications module repository."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.notifications.domain import Notification
from app.modules.notifications.models import NotificationModel
from app.shared.pagination import PageResult


def to_notification(row: NotificationModel) -> Notification:
    return Notification(
        id=row.id,
        customer_id=row.customer_id,
        order_id=row.order_id,
        type=row.type,
        channel=row.channel,
        recipient=row.recipient,
        subject=row.subject,
        body=row.body,
        status=row.status,
        created_at=row.created_at,
    )


class NotificationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, notification: Notification) -> None:
        row = NotificationModel(
            customer_id=notification.customer_id,
            order_id=notification.order_id,
            type=notification.type,
            channel=notification.channel,
            recipient=notification.recipient,
            subject=notification.subject,
            body=notification.body,
            status=notification.status,
            created_at=notification.created_at,
        )
        self.session.add(row)
        self.session.flush()
        notification.id = row.id

    def list_by_customer(
        self, customer_id: int, *, limit: int, offset: int
    ) -> PageResult[Notification]:
        base = select(NotificationModel).where(
            NotificationModel.customer_id == customer_id
        )
        total = self.session.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        rows = list(
            self.session.scalars(
                base.order_by(
                    NotificationModel.created_at.desc(), NotificationModel.id.desc()
                )
                .limit(limit)
                .offset(offset)
            )
        )
        return PageResult(
            items=[to_notification(row) for row in rows], total=int(total)
        )
