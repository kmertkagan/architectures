"""Order HTTP endpoints, including checkout and cancellation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse

from app.api.dependencies import get_scope
from app.api.schemas.common import ErrorBody, ErrorResponse, Page
from app.api.schemas.order import OrderCreate, OrderRead, OrderStatusUpdate
from app.composition import AppScope
from app.modules.ordering.contract import OrderStatus

router = APIRouter(tags=["orders"])


@router.post(
    "/customers/{customer_id}/orders",
    response_model=OrderRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        402: {"model": ErrorResponse, "description": "Payment declined"},
    },
)
def create_order(
    customer_id: int,
    payload: OrderCreate,
    scope: AppScope = Depends(get_scope),
) -> OrderRead | JSONResponse:
    result = scope.ordering.checkout(
        customer_id,
        card_number=payload.payment.card_number,
        card_holder=payload.payment.card_holder,
    )
    if result.declined:
        # Returning a Response bypasses response_model validation. The request
        # transaction still commits the PAYMENT_FAILED order and its payment.
        body = ErrorResponse(
            error=ErrorBody(
                code="payment_declined",
                message="Payment was declined",
                details={"order_id": result.order.id, "reason": result.reason},
            )
        )
        return JSONResponse(
            status_code=402, content=body.model_dump(mode="json")
        )
    return OrderRead.from_snapshot(result.order)


@router.get(
    "/customers/{customer_id}/orders",
    response_model=Page[OrderRead],
)
def list_customer_orders(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: OrderStatus | None = Query(default=None, alias="status"),
    scope: AppScope = Depends(get_scope),
) -> Page[OrderRead]:
    result = scope.ordering.list_orders(
        customer_id,
        limit=limit,
        offset=offset,
        status=status_filter,
    )
    return Page[OrderRead](
        items=[OrderRead.from_snapshot(order) for order in result.items],
        total=result.total,
        limit=limit,
        offset=offset,
    )


@router.get("/orders/{order_id}", response_model=OrderRead)
def get_order(
    order_id: int,
    scope: AppScope = Depends(get_scope),
) -> OrderRead:
    return OrderRead.from_snapshot(scope.ordering.get_order(order_id))


@router.post("/orders/{order_id}/cancel", response_model=OrderRead)
def cancel_order(
    order_id: int,
    scope: AppScope = Depends(get_scope),
) -> OrderRead:
    return OrderRead.from_snapshot(scope.ordering.cancel_order(order_id))


@router.patch("/orders/{order_id}/status", response_model=OrderRead)
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    scope: AppScope = Depends(get_scope),
) -> OrderRead:
    return OrderRead.from_snapshot(
        scope.ordering.update_order_status(order_id, payload.status)
    )
