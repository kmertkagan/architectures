"""API-facing DTOs and the business vocabulary shared by both sides.

These frozen dataclasses are **not** the read model. The read model is the set
of denormalized tables in ``app/read``. The write model is the normalized set
of entities in ``app/write/domain.py``. A DTO is simply the shape the HTTP edge
serializes, so both a command result and a query result can use it. Keeping one
DTO per resource is what preserves the public API across every phase of the
lab.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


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


class NotificationType(str, Enum):
    ORDER_CREATED = "ORDER_CREATED"
    ORDER_CANCELLED = "ORDER_CANCELLED"


class NotificationStatus(str, Enum):
    SENT = "SENT"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class CustomerView:
    id: int
    name: str
    email: str
    phone: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ProductView:
    id: int
    name: str
    description: str | None
    price_cents: int
    stock_quantity: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class CartItemView:
    product_id: int
    product_name: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int


@dataclass(frozen=True, slots=True)
class CartView:
    id: int
    customer_id: int
    items: list[CartItemView]
    total_cents: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class OrderItemView:
    product_id: int
    product_name: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int


@dataclass(frozen=True, slots=True)
class PaymentView:
    status: PaymentStatus
    provider: str
    provider_reference: str | None
    failure_reason: str | None
    amount_cents: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class OrderView:
    id: int
    customer_id: int
    status: OrderStatus
    total_cents: int
    items: list[OrderItemView]
    payment: PaymentView | None
    created_at: datetime
    updated_at: datetime
    cancelled_at: datetime | None


@dataclass(frozen=True, slots=True)
class NotificationView:
    id: int
    customer_id: int
    order_id: int | None
    type: NotificationType
    channel: str
    recipient: str
    subject: str
    body: str
    status: NotificationStatus
    created_at: datetime


@dataclass(frozen=True, slots=True)
class CheckoutResult:
    """Checkout reports a decline as a value, not an exception.

    The write transaction must commit the failed payment record, so the command
    returns normally and the HTTP edge maps ``declined`` to 402.
    """

    order: OrderView
    declined: bool
    reason: str | None = None


__all__ = [
    "CartItemView",
    "CartView",
    "CheckoutResult",
    "CustomerView",
    "NotificationStatus",
    "NotificationType",
    "NotificationView",
    "OrderItemView",
    "OrderStatus",
    "OrderView",
    "PaymentStatus",
    "PaymentView",
    "ProductView",
]
