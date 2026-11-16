"""Ordering module: the public contract.

The ordering module owns carts, orders and payments. It is the only module that
coordinates several other modules, and it does so exclusively through their
published contracts.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol, runtime_checkable

from app.shared.pagination import PageResult


class OrderStatus(str, Enum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    SHIPPED = "SHIPPED"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class PaymentStatus(str, Enum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


@dataclass(frozen=True, slots=True)
class CartItemSnapshot:
    product_id: int
    product_name: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int


@dataclass(frozen=True, slots=True)
class CartSnapshot:
    id: int
    customer_id: int
    items: list[CartItemSnapshot]
    total_cents: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class OrderItemSnapshot:
    product_id: int
    product_name: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int


@dataclass(frozen=True, slots=True)
class PaymentSnapshot:
    status: PaymentStatus
    provider: str
    provider_reference: str | None
    failure_reason: str | None
    amount_cents: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class OrderSnapshot:
    id: int
    customer_id: int
    status: OrderStatus
    total_cents: int
    items: list[OrderItemSnapshot]
    payment: PaymentSnapshot | None
    created_at: datetime
    updated_at: datetime
    cancelled_at: datetime | None


@dataclass(frozen=True, slots=True)
class CheckoutResult:
    """Checkout reports a decline as a value, not an exception.

    The request transaction must commit the failed payment record, so the
    service returns normally and the HTTP edge maps ``declined`` to 402.
    """

    order: OrderSnapshot
    declined: bool
    reason: str | None = None


@runtime_checkable
class Ordering(Protocol):
    """The only way another module or the HTTP edge may use ordering data."""

    def get_cart(self, customer_id: int) -> CartSnapshot: ...

    def add_cart_item(
        self, customer_id: int, product_id: int, quantity: int
    ) -> CartSnapshot: ...

    def update_cart_item(
        self, customer_id: int, product_id: int, quantity: int
    ) -> CartSnapshot: ...

    def remove_cart_item(self, customer_id: int, product_id: int) -> CartSnapshot: ...

    def checkout(
        self, customer_id: int, *, card_number: str, card_holder: str
    ) -> CheckoutResult: ...

    def get_order(self, order_id: int) -> OrderSnapshot: ...

    def list_orders(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> PageResult[OrderSnapshot]: ...

    def cancel_order(self, order_id: int) -> OrderSnapshot: ...

    def update_order_status(
        self, order_id: int, status: OrderStatus
    ) -> OrderSnapshot: ...


__all__ = [
    "CartItemSnapshot",
    "CartSnapshot",
    "CheckoutResult",
    "OrderItemSnapshot",
    "OrderSnapshot",
    "OrderStatus",
    "Ordering",
    "PaymentSnapshot",
    "PaymentStatus",
]
