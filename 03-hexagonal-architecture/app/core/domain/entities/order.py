"""Order entity and its frozen line snapshots."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from app.core.domain.entities.payment import Payment
from app.core.domain.entities.product import Product
from app.core.domain.enums import OrderStatus
from app.core.domain.exceptions import BusinessRuleViolation, ValidationError
from app.core.domain.rules import allowed_targets, can_transition
from app.core.domain.value_objects import Money


@dataclass(slots=True)
class OrderItem:
    """A frozen snapshot of what was bought.

    Product name and price are copied here on purpose. If the product price
    changes later, historical orders must not change with it.
    """

    product_id: int
    product_name: str
    unit_price: Money
    quantity: int
    line_total: Money

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValidationError(
                "Order item quantity must be positive",
                details={"field": "quantity"},
            )


@dataclass(slots=True)
class Order:
    id: int | None
    customer_id: int
    status: OrderStatus
    total: Money
    items: list[OrderItem] = field(default_factory=list)
    payment: Payment | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    cancelled_at: datetime | None = None

    @classmethod
    def create(
        cls,
        *,
        customer_id: int,
        lines: Sequence[tuple[Product, int]],
        now: datetime,
    ) -> "Order":
        items = [
            OrderItem(
                product_id=product.id or 0,
                product_name=product.name,
                unit_price=product.price,
                quantity=quantity,
                line_total=product.price.multiply(quantity),
            )
            for product, quantity in lines
        ]
        total = sum((item.line_total for item in items), Money.zero())
        return cls(
            id=None,
            customer_id=customer_id,
            status=OrderStatus.PENDING,
            total=total,
            items=items,
            payment=None,
            created_at=now,
            updated_at=now,
        )

    def attach_payment(self, payment: Payment) -> None:
        self.payment = payment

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
