"""Ports owned by the application layer.

These Protocols are the dependency inversion point: use cases depend on these
abstractions, and the infrastructure layer supplies SQLAlchemy, HTTP clients or
simulated adapters. Nothing here imports SQLAlchemy or FastAPI.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.application.common import PageResult
from app.domain.entities.cart import Cart
from app.domain.entities.customer import Customer
from app.domain.entities.notification import Notification
from app.domain.entities.order import Order
from app.domain.entities.payment import Payment
from app.domain.entities.product import Product
from app.domain.enums import OrderStatus
from app.domain.value_objects import Email


class CustomerRepository(Protocol):
    def get(self, customer_id: int) -> Customer | None: ...

    def get_by_email(self, email: Email) -> Customer | None: ...

    def add(self, customer: Customer) -> None: ...

    def save(self, customer: Customer) -> None: ...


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


class CartRepository(Protocol):
    def get_by_customer(self, customer_id: int) -> Cart | None: ...

    def create_for_customer(self, customer_id: int) -> Cart: ...

    def save(self, cart: Cart) -> None: ...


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


class PaymentRepository(Protocol):
    def add(self, payment: Payment) -> None: ...

    def save(self, payment: Payment) -> None: ...


class NotificationRepository(Protocol):
    def add(self, notification: Notification) -> None: ...

    def list_by_customer(
        self, customer_id: int, *, limit: int, offset: int
    ) -> PageResult[Notification]: ...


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


class NotificationSender(Protocol):
    """Builds a notification record; persistence belongs to the use case."""

    def send_order_created(
        self, *, customer: Customer, order: Order
    ) -> Notification: ...

    def send_order_cancelled(
        self, *, customer: Customer, order: Order
    ) -> Notification: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


class HealthProbe(Protocol):
    def check(self) -> bool: ...
