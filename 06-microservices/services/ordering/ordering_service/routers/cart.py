"""Cart HTTP endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ordering_service.routers.dependencies import get_service
from ordering_service.schemas import CartItemAdd, CartItemUpdate, CartRead
from ordering_service.service import OrderingService

router = APIRouter(
    prefix="/api/v1/customers/{customer_id}/cart", tags=["cart"]
)


@router.get("", response_model=CartRead)
def get_cart(
    customer_id: int,
    service: OrderingService = Depends(get_service),
) -> CartRead:
    return CartRead.from_snapshot(service.get_cart(customer_id))


@router.post("/items", response_model=CartRead)
def add_cart_item(
    customer_id: int,
    payload: CartItemAdd,
    service: OrderingService = Depends(get_service),
) -> CartRead:
    return CartRead.from_snapshot(
        service.add_cart_item(customer_id, payload.product_id, payload.quantity)
    )


@router.patch("/items/{product_id}", response_model=CartRead)
def update_cart_item(
    customer_id: int,
    product_id: int,
    payload: CartItemUpdate,
    service: OrderingService = Depends(get_service),
) -> CartRead:
    return CartRead.from_snapshot(
        service.update_cart_item(customer_id, product_id, payload.quantity)
    )


@router.delete("/items/{product_id}", response_model=CartRead)
def remove_cart_item(
    customer_id: int,
    product_id: int,
    service: OrderingService = Depends(get_service),
) -> CartRead:
    return CartRead.from_snapshot(
        service.remove_cart_item(customer_id, product_id)
    )
