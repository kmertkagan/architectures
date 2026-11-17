"""Cart HTTP schemas, mapped from the shared DTO."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.contracts import CartItemView, CartView
from app.shared.money import Money


class CartItemAdd(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(default=1, ge=1, le=99)


class CartItemUpdate(BaseModel):
    quantity: int = Field(ge=1, le=99)


class CartItemRead(BaseModel):
    product_id: int
    product_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal

    @classmethod
    def from_view(cls, item: CartItemView) -> "CartItemRead":
        return cls(
            product_id=item.product_id,
            product_name=item.product_name,
            quantity=item.quantity,
            unit_price=Money.from_cents(item.unit_price_cents).amount,
            line_total=Money.from_cents(item.line_total_cents).amount,
        )


class CartRead(BaseModel):
    id: int
    customer_id: int
    items: list[CartItemRead]
    total: Decimal
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, cart: CartView) -> "CartRead":
        return cls(
            id=cart.id,
            customer_id=cart.customer_id,
            items=[CartItemRead.from_view(item) for item in cart.items],
            total=Money.from_cents(cart.total_cents).amount,
            created_at=cart.created_at,
            updated_at=cart.updated_at,
        )
