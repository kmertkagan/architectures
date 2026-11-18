"""Order HTTP schemas, mapped from the ordering module contract."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.modules.ordering.contract import (
    OrderItemSnapshot,
    OrderSnapshot,
    OrderStatus,
)
from app.shared.money import Money
from app.api.schemas.payment import PaymentRead, PaymentRequest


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
            unit_price=Money.from_cents(item.unit_price_cents).amount,
            line_total=Money.from_cents(item.line_total_cents).amount,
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
            total=Money.from_cents(order.total_cents).amount,
            items=[OrderItemRead.from_snapshot(item) for item in order.items],
            payment=(
                PaymentRead.from_snapshot(order.payment)
                if order.payment is not None
                else None
            ),
            created_at=order.created_at,
            updated_at=order.updated_at,
            cancelled_at=order.cancelled_at,
        )
