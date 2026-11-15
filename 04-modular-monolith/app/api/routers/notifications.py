"""Read-only access to the simulated notifications."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_scope
from app.api.schemas.common import Page
from app.api.schemas.notification import NotificationRead
from app.composition import AppScope

router = APIRouter(tags=["notifications"])


@router.get(
    "/customers/{customer_id}/notifications",
    response_model=Page[NotificationRead],
)
def list_customer_notifications(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    scope: AppScope = Depends(get_scope),
) -> Page[NotificationRead]:
    # The notifications module deliberately knows nothing about customers: it
    # stores self-contained messages. The edge checks that the customer exists
    # before asking for a page, so the HTTP contract matches the earlier phases
    # without coupling two modules.
    scope.customers.get(customer_id)
    result = scope.notifications.list_for_customer(
        customer_id, limit=limit, offset=offset
    )
    return Page[NotificationRead](
        items=[
            NotificationRead.from_snapshot(notification)
            for notification in result.items
        ],
        total=result.total,
        limit=limit,
        offset=offset,
    )
