"""Cart HTTP schemas and command translation."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.core.application.commands import AddCartItem, UpdateCartItem
from app.core.domain.entities.cart import Cart, CartItem


class CartItemAdd(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(default=1, ge=1, le=99)

    def to_command(self, customer_id: int) -> AddCartItem:
        return AddCartItem(
            customer_id=customer_id,
            product_id=self.product_id,
            quantity=self.quantity,
        )


class CartItemUpdate(BaseModel):
    quantity: int = Field(ge=1, le=99)

    def to_command(self, customer_id: int, product_id: int) -> UpdateCartItem:
        return UpdateCartItem(
            customer_id=customer_id,
            product_id=product_id,
            quantity=self.quantity,
        )


class CartItemRead(BaseModel):
    product_id: int
    product_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal

    @classmethod
    def from_entity(cls, item: CartItem) -> "CartItemRead":
        if item.product_id is None:  # pragma: no cover
            raise ValueError("Cannot serialise an unsaved cart item")
        return cls(
            product_id=item.product_id,
            product_name=item.product_name,
            quantity=item.quantity,
            unit_price=item.unit_price.amount,
            line_total=item.line_total.amount,
        )


class CartRead(BaseModel):
    id: int
    customer_id: int
    items: list[CartItemRead]
    total: Decimal
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_entity(cls, cart: Cart) -> "CartRead":
        if cart.id is None or cart.created_at is None or cart.updated_at is None:
            raise ValueError("Cannot serialise an unsaved cart")
        return cls(
            id=cart.id,
            customer_id=cart.customer_id,
            items=[CartItemRead.from_entity(item) for item in cart.items],
            total=cart.total.amount,
            created_at=cart.created_at,
            updated_at=cart.updated_at,
        )
