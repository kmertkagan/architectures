"""Order HTTP schemas and command translation."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.core.application.commands import Checkout, UpdateOrderStatus
from app.core.domain.entities.order import Order, OrderItem
from app.core.domain.enums import OrderStatus
from app.adapters.driving.http.schemas.payment import PaymentRead, PaymentRequest


class OrderCreate(BaseModel):
    payment: PaymentRequest

    def to_command(self, customer_id: int) -> Checkout:
        return Checkout(
            customer_id=customer_id,
            card_number=self.payment.card_number,
            card_holder=self.payment.card_holder,
        )


class OrderStatusUpdate(BaseModel):
    status: OrderStatus

    def to_command(self, order_id: int) -> UpdateOrderStatus:
        return UpdateOrderStatus(order_id=order_id, status=self.status)


class OrderItemRead(BaseModel):
    product_id: int
    product_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal

    @classmethod
    def from_entity(cls, item: OrderItem) -> "OrderItemRead":
        return cls(
            product_id=item.product_id,
            product_name=item.product_name,
            quantity=item.quantity,
            unit_price=item.unit_price.amount,
            line_total=item.line_total.amount,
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
    def from_entity(cls, order: Order) -> "OrderRead":
        if order.id is None or order.created_at is None or order.updated_at is None:
            raise ValueError("Cannot serialise an unsaved order")
        return cls(
            id=order.id,
            customer_id=order.customer_id,
            status=order.status,
            total=order.total.amount,
            items=[OrderItemRead.from_entity(item) for item in order.items],
            payment=(
                PaymentRead.from_entity(order.payment)
                if order.payment is not None
                else None
            ),
            created_at=order.created_at,
            updated_at=order.updated_at,
            cancelled_at=order.cancelled_at,
        )
