"""Driven (output) ports: what the core needs from the outside world.

The core defines these Protocols; adapters implement them. Nothing here imports
SQLAlchemy, FastAPI or any other framework, so the dependency points inward.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from app.core.application.common import PageResult
from app.core.domain.entities.cart import Cart
from app.core.domain.entities.customer import Customer
from app.core.domain.entities.notification import Notification
from app.core.domain.entities.order import Order
from app.core.domain.entities.payment import Payment
from app.core.domain.entities.product import Product
from app.core.domain.enums import OrderStatus
from app.core.domain.value_objects import Email


@runtime_checkable
class CustomerRepository(Protocol):
    def get(self, customer_id: int) -> Customer | None: ...

    def get_by_email(self, email: Email) -> Customer | None: ...

    def add(self, customer: Customer) -> None: ...

    def save(self, customer: Customer) -> None: ...


@runtime_checkable
class ProductRepository(Protocol):
    def get(self, product_id: int) -> Product | None: ...

    def list(
        self,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> PageResult[Product]: ...

    def add(self, product: Product) -> None: ...

    def save(self, product: Product) -> None: ...

    def reserve_stock(self, product_id: int, quantity: int) -> bool:
        """Atomically decrement stock; False means somebody else won the race."""
        ...

    def release_stock(self, product_id: int, quantity: int) -> None: ...


@runtime_checkable
class CartRepository(Protocol):
    def get_by_customer(self, customer_id: int) -> Cart | None: ...

    def create_for_customer(self, customer_id: int) -> Cart: ...

    def save(self, cart: Cart) -> None: ...


@runtime_checkable
class OrderRepository(Protocol):
    def add(self, order: Order) -> None: ...

    def get(self, order_id: int) -> Order | None: ...

    def list_by_customer(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> PageResult[Order]: ...

    def try_transition(
        self,
        order_id: int,
        *,
        expected: OrderStatus,
        target: OrderStatus,
        cancelled_at: datetime | None = None,
    ) -> bool:
        """Compare-and-set the status so two concurrent requests cannot both win."""
        ...


@runtime_checkable
class PaymentRepository(Protocol):
    def add(self, payment: Payment) -> None: ...

    def save(self, payment: Payment) -> None: ...


@runtime_checkable
class NotificationRepository(Protocol):
    def add(self, notification: Notification) -> None: ...

    def list_by_customer(
        self, customer_id: int, *, limit: int, offset: int
    ) -> PageResult[Notification]: ...


@runtime_checkable
class UnitOfWork(Protocol):
    """One business transaction.

    Repositories share the same transaction. ``commit`` is the only place that
    makes changes durable; ``close`` always releases the connection and rolls
    back anything uncommitted.
    """

    customers: CustomerRepository
    products: ProductRepository
    carts: CartRepository
    orders: OrderRepository
    payments: PaymentRepository
    notifications: NotificationRepository

    def commit(self) -> None: ...

    def rollback(self) -> None: ...

    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class PaymentResult:
    success: bool
    reference: str | None = None
    failure_reason: str | None = None


@runtime_checkable
class PaymentGateway(Protocol):
    provider_name: str

    def charge(
        self,
        *,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentResult: ...

    def refund(self, *, provider_reference: str | None, amount_cents: int) -> bool: ...


@runtime_checkable
class NotificationSender(Protocol):
    """Builds a notification record; persistence belongs to the use case."""

    def send_order_created(
        self, *, customer: Customer, order: Order
    ) -> Notification: ...

    def send_order_cancelled(
        self, *, customer: Customer, order: Order
    ) -> Notification: ...


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime: ...


@runtime_checkable
class HealthProbe(Protocol):
    def check(self) -> bool: ...
