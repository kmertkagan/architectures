"""Read-only access to the simulated notifications."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.core.application.commands import ListNotifications
from app.core.ports.driving import ListNotificationsPort
from app.adapters.driving.http.deps import get_list_notifications_use_case
from app.adapters.driving.http.schemas.common import Page
from app.adapters.driving.http.schemas.notification import NotificationRead

router = APIRouter(tags=["notifications"])


@router.get(
    "/customers/{customer_id}/notifications",
    response_model=Page[NotificationRead],
)
def list_customer_notifications(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    use_case: ListNotificationsPort = Depends(
        get_list_notifications_use_case
    ),
) -> Page[NotificationRead]:
    result = use_case.execute(
        ListNotifications(
            customer_id=customer_id, limit=limit, offset=offset
        )
    )
    return Page[NotificationRead](
        items=[
            NotificationRead.from_entity(notification)
            for notification in result.items
        ],
        total=result.total,
        limit=limit,
        offset=offset,
    )
