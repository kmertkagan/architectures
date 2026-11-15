"""Order HTTP endpoints, including checkout and cancellation."""

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_order_service
from app.models.enums import OrderStatus
from app.models.order import Order
from app.schemas.common import Page
from app.schemas.order import OrderCreate, OrderRead, OrderStatusUpdate
from app.services.order_service import OrderService

router = APIRouter(tags=["orders"])


@router.post(
    "/customers/{customer_id}/orders",
    response_model=OrderRead,
    status_code=status.HTTP_201_CREATED,
)
def create_order(
    customer_id: int,
    payload: OrderCreate,
    service: OrderService = Depends(get_order_service),
) -> Order:
    return service.create(customer_id, payload)


@router.get(
    "/customers/{customer_id}/orders",
    response_model=Page[OrderRead],
)
def list_customer_orders(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: OrderStatus | None = Query(default=None),
    service: OrderService = Depends(get_order_service),
) -> Page[OrderRead]:
    orders, total = service.list_for_customer(
        customer_id, limit=limit, offset=offset, status=status
    )
    return Page[OrderRead](
        items=[OrderRead.model_validate(order) for order in orders],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/orders/{order_id}", response_model=OrderRead)
def get_order(
    order_id: int,
    service: OrderService = Depends(get_order_service),
) -> Order:
    return service.get(order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderRead)
def cancel_order(
    order_id: int,
    service: OrderService = Depends(get_order_service),
) -> Order:
    return service.cancel(order_id)


@router.patch("/orders/{order_id}/status", response_model=OrderRead)
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    service: OrderService = Depends(get_order_service),
) -> Order:
    return service.update_status(order_id, payload)
