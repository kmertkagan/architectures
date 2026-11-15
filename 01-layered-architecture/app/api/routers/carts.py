"""Cart HTTP endpoints.

The cart belongs to a customer, so every path is nested under
/customers/{customer_id}/cart.
"""

from fastapi import APIRouter, Depends

from app.api.deps import get_cart_service
from app.models.cart import Cart
from app.schemas.cart import CartItemAdd, CartItemUpdate, CartRead
from app.services.cart_service import CartService

router = APIRouter(prefix="/customers/{customer_id}/cart", tags=["cart"])


@router.get("", response_model=CartRead)
def get_cart(
    customer_id: int,
    service: CartService = Depends(get_cart_service),
) -> Cart:
    return service.get(customer_id)


@router.post("/items", response_model=CartRead)
def add_cart_item(
    customer_id: int,
    payload: CartItemAdd,
    service: CartService = Depends(get_cart_service),
) -> Cart:
    return service.add_item(customer_id, payload)


@router.patch("/items/{product_id}", response_model=CartRead)
def update_cart_item(
    customer_id: int,
    product_id: int,
    payload: CartItemUpdate,
    service: CartService = Depends(get_cart_service),
) -> Cart:
    return service.update_item(customer_id, product_id, payload)


@router.delete("/items/{product_id}", response_model=CartRead)
def remove_cart_item(
    customer_id: int,
    product_id: int,
    service: CartService = Depends(get_cart_service),
) -> Cart:
    return service.remove_item(customer_id, product_id)
