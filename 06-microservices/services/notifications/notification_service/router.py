"""Notification endpoints: one public read model plus internal write hooks.

The service never validates that the customer exists. It receives an already
composed message from the ordering service, which does know the customer. The
gateway adds the 404 behaviour the public contract expects.
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from notification_service.clock import Clock
from notification_service.repository import NotificationRepository
from notification_service.schemas import (
    NotificationRead,
    OrderEmailRequest,
    Page,
)
from notification_service.service import NotificationService, OrderEmail

public_router = APIRouter(prefix="/api/v1", tags=["notifications"])
internal_router = APIRouter(prefix="/internal/notifications", tags=["internal"])


def get_session(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_clock(request: Request) -> Clock:
    return request.app.state.clock


def get_service(
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> NotificationService:
    return NotificationService(NotificationRepository(session), clock)


@public_router.get(
    "/customers/{customer_id}/notifications",
    response_model=Page[NotificationRead],
)
def list_notifications(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: NotificationService = Depends(get_service),
) -> Page[NotificationRead]:
    result = service.list_for_customer(customer_id, limit=limit, offset=offset)
    return Page[NotificationRead](
        items=[
            NotificationRead.from_snapshot(notification)
            for notification in result.items
        ],
        total=result.total,
        limit=limit,
        offset=offset,
    )


@internal_router.post(
    "/order-placed",
    response_model=NotificationRead,
    status_code=status.HTTP_201_CREATED,
)
def notify_order_placed(
    payload: OrderEmailRequest,
    service: NotificationService = Depends(get_service),
) -> NotificationRead:
    """Write the simulated order-confirmation e-mail.

    The ordering service calls this only after its own order commit. A failure
    here leaves a committed order without an e-mail: the lab accepts that
    eventual-consistency gap and names the outbox pattern in Phase 8.
    """
    notification = service.send_order_created(_email(payload))
    return NotificationRead.from_snapshot(notification)


@internal_router.post(
    "/order-cancelled",
    response_model=NotificationRead,
    status_code=status.HTTP_201_CREATED,
)
def notify_order_cancelled(
    payload: OrderEmailRequest,
    service: NotificationService = Depends(get_service),
) -> NotificationRead:
    notification = service.send_order_cancelled(_email(payload))
    return NotificationRead.from_snapshot(notification)


def _email(payload: OrderEmailRequest) -> OrderEmail:
    return OrderEmail(
        order_id=payload.order_id,
        customer_id=payload.customer_id,
        customer_name=payload.customer_name,
        recipient=payload.recipient,
        amount_cents=payload.amount_cents,
    )
