"""Order HTTP endpoints, including checkout and cancellation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status

from app.core.application.commands import CancelOrder, ListOrders
from app.core.ports.driving import (
    CancelOrderPort,
    CheckoutPort,
    GetOrderPort,
    ListOrdersPort,
    UpdateOrderStatusPort,
)
from app.core.domain.enums import OrderStatus
from app.adapters.driving.http.deps import (
    get_cancel_order_use_case,
    get_checkout_order_use_case,
    get_get_order_use_case,
    get_list_orders_use_case,
    get_update_order_status_use_case,
)
from app.adapters.driving.http.schemas.common import Page
from app.adapters.driving.http.schemas.order import (
    OrderCreate,
    OrderRead,
    OrderStatusUpdate,
)

router = APIRouter(tags=["orders"])


@router.post(
    "/customers/{customer_id}/orders",
    response_model=OrderRead,
    status_code=status.HTTP_201_CREATED,
)
def create_order(
    customer_id: int,
    payload: OrderCreate,
    use_case: CheckoutPort = Depends(get_checkout_order_use_case),
) -> OrderRead:
    return OrderRead.from_entity(use_case.execute(payload.to_command(customer_id)))


@router.get(
    "/customers/{customer_id}/orders",
    response_model=Page[OrderRead],
)
def list_customer_orders(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: OrderStatus | None = Query(default=None),
    use_case: ListOrdersPort = Depends(get_list_orders_use_case),
) -> Page[OrderRead]:
    result = use_case.execute(
        ListOrders(
            customer_id=customer_id,
            limit=limit,
            offset=offset,
            status=status,
        )
    )
    return Page[OrderRead](
        items=[OrderRead.from_entity(order) for order in result.items],
        total=result.total,
        limit=limit,
        offset=offset,
    )


@router.get("/orders/{order_id}", response_model=OrderRead)
def get_order(
    order_id: int,
    use_case: GetOrderPort = Depends(get_get_order_use_case),
) -> OrderRead:
    return OrderRead.from_entity(use_case.execute(order_id))


@router.post("/orders/{order_id}/cancel", response_model=OrderRead)
def cancel_order(
    order_id: int,
    use_case: CancelOrderPort = Depends(get_cancel_order_use_case),
) -> OrderRead:
    return OrderRead.from_entity(use_case.execute(CancelOrder(order_id=order_id)))


@router.patch("/orders/{order_id}/status", response_model=OrderRead)
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    use_case: UpdateOrderStatusPort = Depends(
        get_update_order_status_use_case
    ),
) -> OrderRead:
    return OrderRead.from_entity(use_case.execute(payload.to_command(order_id)))
