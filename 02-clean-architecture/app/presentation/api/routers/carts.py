"""Cart HTTP endpoints.

The cart belongs to a customer, so every path is nested under
/customers/{customer_id}/cart.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.application.commands import RemoveCartItem
from app.application.use_cases.carts import (
    AddCartItemUseCase,
    GetCartUseCase,
    RemoveCartItemUseCase,
    UpdateCartItemUseCase,
)
from app.presentation.api.deps import (
    get_add_cart_item_use_case,
    get_get_cart_use_case,
    get_remove_cart_item_use_case,
    get_update_cart_item_use_case,
)
from app.presentation.api.schemas.cart import (
    CartItemAdd,
    CartItemUpdate,
    CartRead,
)

router = APIRouter(prefix="/customers/{customer_id}/cart", tags=["cart"])


@router.get("", response_model=CartRead)
def get_cart(
    customer_id: int,
    use_case: GetCartUseCase = Depends(get_get_cart_use_case),
) -> CartRead:
    return CartRead.from_entity(use_case.execute(customer_id))


@router.post("/items", response_model=CartRead)
def add_cart_item(
    customer_id: int,
    payload: CartItemAdd,
    use_case: AddCartItemUseCase = Depends(get_add_cart_item_use_case),
) -> CartRead:
    return CartRead.from_entity(
        use_case.execute(payload.to_command(customer_id))
    )


@router.patch("/items/{product_id}", response_model=CartRead)
def update_cart_item(
    customer_id: int,
    product_id: int,
    payload: CartItemUpdate,
    use_case: UpdateCartItemUseCase = Depends(get_update_cart_item_use_case),
) -> CartRead:
    return CartRead.from_entity(
        use_case.execute(payload.to_command(customer_id, product_id))
    )


@router.delete("/items/{product_id}", response_model=CartRead)
def remove_cart_item(
    customer_id: int,
    product_id: int,
    use_case: RemoveCartItemUseCase = Depends(get_remove_cart_item_use_case),
) -> CartRead:
    command = RemoveCartItem(customer_id=customer_id, product_id=product_id)
    return CartRead.from_entity(use_case.execute(command))
