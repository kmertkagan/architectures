"""Read-only access to the simulated notifications."""

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_notification_service
from app.schemas.common import Page
from app.schemas.notification import NotificationRead
from app.services.notification_service import NotificationService

router = APIRouter(tags=["notifications"])


@router.get(
    "/customers/{customer_id}/notifications",
    response_model=Page[NotificationRead],
)
def list_customer_notifications(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: NotificationService = Depends(get_notification_service),
) -> Page[NotificationRead]:
    notifications, total = service.list_for_customer(
        customer_id, limit=limit, offset=offset
    )
    return Page[NotificationRead](
        items=[NotificationRead.model_validate(item) for item in notifications],
        total=total,
        limit=limit,
        offset=offset,
    )
