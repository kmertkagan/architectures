"""The ordering service's outbound ports and their data shapes.

These protocols are the *only* way the ordering application code reaches
another service. The application never imports an HTTP client, so tests can
swap in an in-process fake and exercise a real distributed workflow without a
network.

Each dataclass is a snapshot. Holding one cannot mutate another service's
state; the peer remains the source of truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol, runtime_checkable


class PaymentStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


@dataclass(frozen=True, slots=True)
class CustomerView:
    id: int
    name: str
    email: str


@dataclass(frozen=True, slots=True)
class ProductView:
    id: int
    name: str
    price_cents: int
    stock_quantity: int
    is_active: bool


@dataclass(frozen=True, slots=True)
class PaymentView:
    order_id: int
    status: PaymentStatus
    provider: str
    provider_reference: str | None
    failure_reason: str | None
    amount_cents: int
    created_at: datetime


@runtime_checkable
class CustomersPort(Protocol):
    def get(self, customer_id: int) -> CustomerView:
        """Return the customer or raise ``NotFoundError``."""
        ...


@runtime_checkable
class CatalogPort(Protocol):
    def get_product(self, product_id: int) -> ProductView:
        """Return a product or raise ``NotFoundError``."""
        ...

    def reserve(self, product_id: int, quantity: int) -> bool:
        """Atomically reserve stock; ``False`` means the race was lost."""
        ...

    def release(self, product_id: int, quantity: int) -> None:
        """Compensate a reservation. Called when a later step fails."""
        ...


@runtime_checkable
class PaymentsPort(Protocol):
    def charge(
        self,
        *,
        order_id: int,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentView:
        """Charge the order once. A retry returns the stored outcome."""
        ...

    def get(self, order_id: int) -> PaymentView:
        """Return the payment or raise ``NotFoundError``."""
        ...

    def refund(self, order_id: int) -> PaymentView:
        """Refund a successful payment. Idempotent for an already refunded one."""
        ...


@runtime_checkable
class NotificationsPort(Protocol):
    def order_placed(
        self,
        *,
        order_id: int,
        customer_id: int,
        customer_name: str,
        recipient: str,
        amount_cents: int,
    ) -> None: ...

    def order_cancelled(
        self,
        *,
        order_id: int,
        customer_id: int,
        customer_name: str,
        recipient: str,
        amount_cents: int,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class Remotes:
    """The four peers this service talks to, injectable as a group."""

    customers: CustomersPort
    catalog: CatalogPort
    payments: PaymentsPort
    notifications: NotificationsPort

    def close(self) -> None:
        for port in (
            self.customers,
            self.catalog,
            self.payments,
            self.notifications,
        ):
            close = getattr(port, "close", None)
            if close is not None:
                close()
