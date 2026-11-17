"""HTTP request and response models for the ordering service."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ordering_service.domain import OrderStatus
from ordering_service.remotes import PaymentView
from ordering_service.service import (
    CartItemSnapshot,
    CartSnapshot,
    OrderItemSnapshot,
    OrderSnapshot,
)

T = TypeVar("T")
CENTS_PER_UNIT = Decimal("100")


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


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
    def from_snapshot(cls, item: CartItemSnapshot) -> "CartItemRead":
        return cls(
            product_id=item.product_id,
            product_name=item.product_name,
            quantity=item.quantity,
            unit_price=_money(item.unit_price_cents),
            line_total=_money(item.line_total_cents),
        )


class CartRead(BaseModel):
    id: int
    customer_id: int
    items: list[CartItemRead]
    total: Decimal
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_snapshot(cls, cart: CartSnapshot) -> "CartRead":
        return cls(
            id=cart.id,
            customer_id=cart.customer_id,
            items=[CartItemRead.from_snapshot(item) for item in cart.items],
            total=_money(cart.total_cents),
            created_at=cart.created_at,
            updated_at=cart.updated_at,
        )


class PaymentRequest(BaseModel):
    """Card input, never card storage.

    The simulated provider only looks at the last four digits. A real provider
    would hand the client a token before this request is made.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    card_number: str = Field(min_length=13, max_length=19)
    card_holder: str = Field(min_length=2, max_length=120)

    @field_validator("card_number", mode="before")
    @classmethod
    def normalize_card_number(cls, value: object) -> object:
        if isinstance(value, str):
            return value.replace(" ", "").replace("-", "")
        return value

    @field_validator("card_number")
    @classmethod
    def validate_card_number(cls, value: str) -> str:
        if not value.isdigit():
            raise ValueError("card_number must contain digits only")
        return value


class PaymentRead(BaseModel):
    status: str
    provider: str
    provider_reference: str | None
    failure_reason: str | None
    amount: Decimal
    created_at: datetime

    @classmethod
    def from_view(cls, payment: PaymentView) -> "PaymentRead":
        return cls(
            status=payment.status.value,
            provider=payment.provider,
            provider_reference=payment.provider_reference,
            failure_reason=payment.failure_reason,
            amount=_money(payment.amount_cents),
            created_at=payment.created_at,
        )


class OrderCreate(BaseModel):
    payment: PaymentRequest


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


class OrderItemRead(BaseModel):
    product_id: int
    product_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal

    @classmethod
    def from_snapshot(cls, item: OrderItemSnapshot) -> "OrderItemRead":
        return cls(
            product_id=item.product_id,
            product_name=item.product_name,
            quantity=item.quantity,
            unit_price=_money(item.unit_price_cents),
            line_total=_money(item.line_total_cents),
        )


class OrderRead(BaseModel):
    id: int
    customer_id: int
    status: OrderStatus
    total: Decimal
    items: list[OrderItemRead]
    payment: PaymentRead | None
    created_at: datetime
    updated_at: datetime
    cancelled_at: datetime | None

    @classmethod
    def from_snapshot(cls, order: OrderSnapshot) -> "OrderRead":
        return cls(
            id=order.id,
            customer_id=order.customer_id,
            status=order.status,
            total=_money(order.total_cents),
            items=[OrderItemRead.from_snapshot(item) for item in order.items],
            payment=(
                PaymentRead.from_view(order.payment)
                if order.payment is not None
                else None
            ),
            created_at=order.created_at,
            updated_at=order.updated_at,
            cancelled_at=order.cancelled_at,
        )


def _money(cents: int) -> Decimal:
    return (Decimal(cents) / CENTS_PER_UNIT).quantize(Decimal("0.01"))
