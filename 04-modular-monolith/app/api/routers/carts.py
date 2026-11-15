"""Cart HTTP endpoints backed by the ordering contract."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.dependencies import get_scope
from app.api.schemas.cart import CartItemAdd, CartItemUpdate, CartRead
from app.composition import AppScope

router = APIRouter(prefix="/customers/{customer_id}/cart", tags=["cart"])


@router.get("", response_model=CartRead)
def get_cart(
    customer_id: int,
    scope: AppScope = Depends(get_scope),
) -> CartRead:
    return CartRead.from_snapshot(scope.ordering.get_cart(customer_id))


@router.post("/items", response_model=CartRead)
def add_cart_item(
    customer_id: int,
    payload: CartItemAdd,
    scope: AppScope = Depends(get_scope),
) -> CartRead:
    cart = scope.ordering.add_cart_item(
        customer_id, payload.product_id, payload.quantity
    )
    return CartRead.from_snapshot(cart)


@router.patch("/items/{product_id}", response_model=CartRead)
def update_cart_item(
    customer_id: int,
    product_id: int,
    payload: CartItemUpdate,
    scope: AppScope = Depends(get_scope),
) -> CartRead:
    cart = scope.ordering.update_cart_item(
        customer_id, product_id, payload.quantity
    )
    return CartRead.from_snapshot(cart)


@router.delete("/items/{product_id}", response_model=CartRead)
def remove_cart_item(
    customer_id: int,
    product_id: int,
    scope: AppScope = Depends(get_scope),
) -> CartRead:
    return CartRead.from_snapshot(
        scope.ordering.remove_cart_item(customer_id, product_id)
    )
