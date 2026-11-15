"""Ordering domain: cart, order, line snapshots and payment.

The domain knows nothing about other modules. A cart line stores only a
product ID and a quantity; product names and prices are enriched by the service
through the catalog contract. At checkout the service passes frozen line inputs
into ``Order.create``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from app.modules.ordering.contract import OrderStatus, PaymentStatus
from app.modules.ordering.rules import allowed_targets, can_transition
from app.shared.errors import BusinessRuleViolation, ValidationError
from app.shared.money import Money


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

    Product name and price are copied here on purpose. If the catalog price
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
class Payment:
    id: int | None
    order_id: int
    amount: Money
    status: PaymentStatus
    provider: str
    provider_reference: str | None
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def create_pending(
        cls,
        *,
        order_id: int,
        amount: Money,
        provider: str,
        now: datetime,
    ) -> "Payment":
        return cls(
            id=None,
            order_id=order_id,
            amount=amount,
            status=PaymentStatus.PENDING,
            provider=provider,
            provider_reference=None,
            failure_reason=None,
            created_at=now,
            updated_at=now,
        )

    def mark_succeeded(self, reference: str, now: datetime) -> None:
        self.status = PaymentStatus.SUCCESS
        self.provider_reference = reference
        self.failure_reason = None
        self.touch(now)

    def mark_failed(self, reason: str, now: datetime) -> None:
        self.status = PaymentStatus.FAILED
        self.provider_reference = None
        self.failure_reason = reason
        self.touch(now)

    def mark_refunded(self, now: datetime) -> None:
        self.status = PaymentStatus.REFUNDED
        self.touch(now)

    def touch(self, now: datetime) -> None:
        self.updated_at = now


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
