"""Ordering domain: cart, order, line snapshots and status rules.

The domain has no payment entity any more. Payment state belongs to the
payments service; this service keeps only a read-only ``PaymentView`` that it
receives over HTTP. That removal is the visible difference from Phase 5.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from ordering_service.errors import BusinessRuleViolation, ValidationError
from ordering_service.values import Money


class OrderStatus(str, Enum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    SHIPPED = "SHIPPED"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


ALLOWED_STATUS_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.CONFIRMED: frozenset({OrderStatus.SHIPPED}),
    OrderStatus.SHIPPED: frozenset({OrderStatus.DELIVERED}),
}


def can_transition(current: OrderStatus, target: OrderStatus) -> bool:
    return target in ALLOWED_STATUS_TRANSITIONS.get(current, frozenset())


def allowed_targets(current: OrderStatus) -> list[str]:
    return sorted(
        status.value for status in ALLOWED_STATUS_TRANSITIONS.get(current, ())
    )


@dataclass(slots=True)
class CartItem:
    product_id: int
    quantity: int

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValidationError(
                "Cart item quantity must be positive",
                details={"field": "quantity"},
            )


@dataclass(slots=True)
class Cart:
    id: int | None
    customer_id: int
    items: list[CartItem] = field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def find_item(self, product_id: int) -> CartItem | None:
        return next(
            (item for item in self.items if item.product_id == product_id), None
        )

    def add_item(self, product_id: int, quantity: int, now: datetime) -> None:
        existing = self.find_item(product_id)
        if existing is not None:
            existing.quantity += quantity
        else:
            self.items.append(CartItem(product_id=product_id, quantity=quantity))
        self.touch(now)

    def change_quantity(
        self, product_id: int, quantity: int, now: datetime
    ) -> None:
        item = self.find_item(product_id)
        if item is None:
            raise BusinessRuleViolation(
                "Cart item is not present",
                details={"reason": "missing_cart_item", "product_id": product_id},
            )
        item.quantity = quantity
        self.touch(now)

    def remove_item(self, product_id: int, now: datetime) -> None:
        self.items = [item for item in self.items if item.product_id != product_id]
        self.touch(now)

    def clear(self, now: datetime) -> None:
        self.items.clear()
        self.touch(now)

    def touch(self, now: datetime) -> None:
        self.updated_at = now


@dataclass(frozen=True, slots=True)
class OrderLineInput:
    """A validated checkout line, built from a catalog snapshot."""

    product_id: int
    product_name: str
    unit_price_cents: int
    quantity: int

    @property
    def line_total_cents(self) -> int:
        return self.unit_price_cents * self.quantity


@dataclass(frozen=True, slots=True)
class OrderItem:
    """A frozen snapshot of what was bought.

    Name and price are copied at checkout so a later catalog change cannot
    rewrite history. This is a local copy, not a foreign key.
    """

    product_id: int
    product_name: str
    unit_price: Money
    quantity: int
    line_total: Money


@dataclass(slots=True)
class Order:
    id: int | None
    customer_id: int
    status: OrderStatus
    total: Money
    items: list[OrderItem] = field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    cancelled_at: datetime | None = None

    @classmethod
    def create(
        cls,
        *,
        customer_id: int,
        lines: Sequence[OrderLineInput],
        now: datetime,
    ) -> "Order":
        items = [
            OrderItem(
                product_id=line.product_id,
                product_name=line.product_name,
                unit_price=Money.from_cents(line.unit_price_cents),
                quantity=line.quantity,
                line_total=Money.from_cents(line.line_total_cents),
            )
            for line in lines
        ]
        total = sum((item.line_total for item in items), Money.zero())
        return cls(
            id=None,
            customer_id=customer_id,
            status=OrderStatus.PENDING,
            total=total,
            items=items,
            created_at=now,
            updated_at=now,
        )

    def mark_confirmed(self, now: datetime) -> None:
        self.status = OrderStatus.CONFIRMED
        self.touch(now)

    def mark_payment_failed(self, now: datetime) -> None:
        self.status = OrderStatus.PAYMENT_FAILED
        self.touch(now)

    def cancel(self, now: datetime) -> None:
        if self.status == OrderStatus.CANCELLED:
            raise BusinessRuleViolation(
                "Order is already cancelled",
                details={"reason": "already_cancelled", "order_id": self.id},
            )
        if self.status != OrderStatus.CONFIRMED:
            raise BusinessRuleViolation(
                f"Order in status {self.status.value} cannot be cancelled",
                details={
                    "reason": "invalid_transition",
                    "current_status": self.status.value,
                    "allowed_statuses": [OrderStatus.CONFIRMED.value],
                },
            )
        self.status = OrderStatus.CANCELLED
        self.cancelled_at = now
        self.touch(now)

    def transition_to(self, target: OrderStatus, now: datetime) -> None:
        if not can_transition(self.status, target):
            raise BusinessRuleViolation(
                f"Cannot change order status from {self.status.value} "
                f"to {target.value}",
                details={
                    "reason": "invalid_transition",
                    "current_status": self.status.value,
                    "target_status": target.value,
                    "allowed_statuses": allowed_targets(self.status),
                },
            )
        self.status = target
        self.touch(now)

    def touch(self, now: datetime) -> None:
        self.updated_at = now
