"""Cart HTTP endpoints.

The GET reads a denormalized cart view with precomputed totals. The mutations
are commands that update the normalized cart tables and record a projection
event.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.dependencies import get_commands, get_queries
from app.api.schemas.cart import CartItemAdd, CartItemUpdate, CartRead
from app.composition import CommandScope, QueryScope

router = APIRouter(prefix="/customers/{customer_id}/cart", tags=["cart"])


@router.get("", response_model=CartRead)
def get_cart(
    customer_id: int,
    scope: QueryScope = Depends(get_queries),
) -> CartRead:
    return CartRead.from_view(scope.queries.get_cart(customer_id))


@router.post("/items", response_model=CartRead)
def add_cart_item(
    customer_id: int,
    payload: CartItemAdd,
    scope: CommandScope = Depends(get_commands),
) -> CartRead:
    cart = scope.commands.add_cart_item(
        customer_id, payload.product_id, payload.quantity
    )
    scope.commit_and_project()
    return CartRead.from_view(cart)


@router.patch("/items/{product_id}", response_model=CartRead)
def update_cart_item(
    customer_id: int,
    product_id: int,
    payload: CartItemUpdate,
    scope: CommandScope = Depends(get_commands),
) -> CartRead:
    cart = scope.commands.update_cart_item(
        customer_id, product_id, payload.quantity
    )
    scope.commit_and_project()
    return CartRead.from_view(cart)


@router.delete("/items/{product_id}", response_model=CartRead)
def remove_cart_item(
    customer_id: int,
    product_id: int,
    scope: CommandScope = Depends(get_commands),
) -> CartRead:
    cart = scope.commands.remove_cart_item(customer_id, product_id)
    scope.commit_and_project()
    return CartRead.from_view(cart)
