"""Cart HTTP endpoints.

The cart belongs to a customer, so every path is nested under
/customers/{customer_id}/cart.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.application.commands import RemoveCartItem
from app.core.ports.driving import (
    AddCartItemPort,
    GetCartPort,
    RemoveCartItemPort,
    UpdateCartItemPort,
)
from app.adapters.driving.http.deps import (
    get_add_cart_item_use_case,
    get_get_cart_use_case,
    get_remove_cart_item_use_case,
    get_update_cart_item_use_case,
)
from app.adapters.driving.http.schemas.cart import (
    CartItemAdd,
    CartItemUpdate,
    CartRead,
)

router = APIRouter(prefix="/customers/{customer_id}/cart", tags=["cart"])


@router.get("", response_model=CartRead)
def get_cart(
    customer_id: int,
    use_case: GetCartPort = Depends(get_get_cart_use_case),
) -> CartRead:
    return CartRead.from_entity(use_case.execute(customer_id))


@router.post("/items", response_model=CartRead)
def add_cart_item(
    customer_id: int,
    payload: CartItemAdd,
    use_case: AddCartItemPort = Depends(get_add_cart_item_use_case),
) -> CartRead:
    return CartRead.from_entity(
        use_case.execute(payload.to_command(customer_id))
    )


@router.patch("/items/{product_id}", response_model=CartRead)
def update_cart_item(
    customer_id: int,
    product_id: int,
    payload: CartItemUpdate,
    use_case: UpdateCartItemPort = Depends(get_update_cart_item_use_case),
) -> CartRead:
    return CartRead.from_entity(
        use_case.execute(payload.to_command(customer_id, product_id))
    )


@router.delete("/items/{product_id}", response_model=CartRead)
def remove_cart_item(
    customer_id: int,
    product_id: int,
    use_case: RemoveCartItemPort = Depends(get_remove_cart_item_use_case),
) -> CartRead:
    command = RemoveCartItem(customer_id=customer_id, product_id=product_id)
    return CartRead.from_entity(use_case.execute(command))
