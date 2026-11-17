"""Order HTTP endpoints, including the distributed checkout."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse

from ordering_service.domain import OrderStatus
from ordering_service.routers.dependencies import get_service
from ordering_service.schemas import (
    ErrorBody,
    ErrorResponse,
    OrderCreate,
    OrderRead,
    OrderStatusUpdate,
    Page,
)
from ordering_service.service import OrderingService

router = APIRouter(tags=["orders"])


@router.post(
    "/api/v1/customers/{customer_id}/orders",
    response_model=OrderRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        402: {"model": ErrorResponse, "description": "Payment declined"},
        409: {"model": ErrorResponse, "description": "Checkout conflict"},
        502: {"model": ErrorResponse, "description": "A peer service failed"},
    },
)
def create_order(
    customer_id: int,
    payload: OrderCreate,
    service: OrderingService = Depends(get_service),
) -> OrderRead | JSONResponse:
    result = service.checkout(
        customer_id,
        card_number=payload.payment.card_number,
        card_holder=payload.payment.card_holder,
    )
    if result.declined:
        # Returning a Response bypasses response_model validation. The local
        # transaction still commits the PAYMENT_FAILED order.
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
    "/api/v1/customers/{customer_id}/orders",
    response_model=Page[OrderRead],
)
def list_customer_orders(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: OrderStatus | None = Query(default=None, alias="status"),
    service: OrderingService = Depends(get_service),
) -> Page[OrderRead]:
    result = service.list_orders(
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


@router.get("/api/v1/orders/{order_id}", response_model=OrderRead)
def get_order(
    order_id: int,
    service: OrderingService = Depends(get_service),
) -> OrderRead:
    return OrderRead.from_snapshot(service.get_order(order_id))


@router.post("/api/v1/orders/{order_id}/cancel", response_model=OrderRead)
def cancel_order(
    order_id: int,
    service: OrderingService = Depends(get_service),
) -> OrderRead:
    return OrderRead.from_snapshot(service.cancel_order(order_id))


@router.patch("/api/v1/orders/{order_id}/status", response_model=OrderRead)
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    service: OrderingService = Depends(get_service),
) -> OrderRead:
    return OrderRead.from_snapshot(
        service.update_order_status(order_id, payload.status)
    )
