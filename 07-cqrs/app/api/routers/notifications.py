"""Read-only access to the simulated notifications.

Notifications are served from the read model. The customer existence check is
also a read-model query, which means the endpoint cannot see a customer whose
creation has not been projected yet. That is eventual consistency, visible.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_queries
from app.api.schemas.common import Page
from app.api.schemas.notification import NotificationRead
from app.composition import QueryScope

router = APIRouter(tags=["notifications"])


@router.get(
    "/customers/{customer_id}/notifications",
    response_model=Page[NotificationRead],
)
def list_customer_notifications(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    scope: QueryScope = Depends(get_queries),
) -> Page[NotificationRead]:
    result = scope.queries.list_notifications(
        customer_id, limit=limit, offset=offset
    )
    return Page[NotificationRead](
        items=[
            NotificationRead.from_view(notification)
            for notification in result.items
        ],
        total=result.total,
        limit=limit,
        offset=offset,
    )
