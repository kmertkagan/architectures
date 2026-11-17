"""In-process fakes for the ordering service's four outbound ports.

They behave like the real services at the boundary that matters:

* a missing customer or product raises ``NotFoundError``;
* a reservation is atomic and returns ``False`` instead of raising;
* a charge is stored once per order and a declined card is a normal answer;
* simulated e-mails are recorded, never sent.

No HTTP, no database, no sleeping. The ordering service cannot tell the
difference, which is exactly why the ports exist.
"""

from __future__ import annotations

from dataclasses import replace

from tests.conftest import NOW
from ordering_service.errors import BusinessRuleViolation, NotFoundError, RemoteUnavailableError
from ordering_service.remotes import (
    CustomerView,
    PaymentStatus,
    PaymentView,
    ProductView,
)


class FakeCustomers:
    def __init__(self) -> None:
        self.rows: dict[int, CustomerView] = {}

    def add(self, customer_id: int, name: str, email: str) -> CustomerView:
        view = CustomerView(id=customer_id, name=name, email=email)
        self.rows[customer_id] = view
        return view

    def get(self, customer_id: int) -> CustomerView:
        customer = self.rows.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return customer


class FakeCatalog:
    def __init__(self) -> None:
        self.rows: dict[int, ProductView] = {}
        self.fail_reserve_for: set[int] = set()

    def add(
        self,
        product_id: int,
        *,
        name: str,
        price_cents: int,
        stock: int,
        is_active: bool = True,
    ) -> ProductView:
        view = ProductView(
            id=product_id,
            name=name,
            price_cents=price_cents,
            stock_quantity=stock,
            is_active=is_active,
        )
        self.rows[product_id] = view
        return view

    def get_product(self, product_id: int) -> ProductView:
        product = self.rows.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        return product

    def reserve(self, product_id: int, quantity: int) -> bool:
        product = self.get_product(product_id)
        if product_id in self.fail_reserve_for:
            return False
        if not product.is_active or product.stock_quantity < quantity:
            return False
        self.rows[product_id] = replace(
            product, stock_quantity=product.stock_quantity - quantity
        )
        return True

    def release(self, product_id: int, quantity: int) -> None:
        product = self.get_product(product_id)
        self.rows[product_id] = replace(
            product, stock_quantity=product.stock_quantity + quantity
        )

    def stock(self, product_id: int) -> int:
        return self.rows[product_id].stock_quantity


class FakePayments:
    def __init__(self, *, fail_with: Exception | None = None) -> None:
        self.rows: dict[int, PaymentView] = {}
        self.fail_with = fail_with
        self.charge_calls = 0

    def charge(
        self,
        *,
        order_id: int,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentView:
        self.charge_calls += 1
        if self.fail_with is not None:
            raise self.fail_with
        existing = self.rows.get(order_id)
        if existing is not None:
            return existing

        declined = card_number.endswith("0002")
        payment = PaymentView(
            order_id=order_id,
            status=PaymentStatus.FAILED if declined else PaymentStatus.SUCCESS,
            provider="simulated",
            provider_reference=None if declined else f"SIM-TEST{order_id:04d}",
            failure_reason="card_declined" if declined else None,
            amount_cents=amount_cents,
            created_at=NOW,
        )
        self.rows[order_id] = payment
        return payment

    def get(self, order_id: int) -> PaymentView:
        payment = self.rows.get(order_id)
        if payment is None:
            raise NotFoundError.for_resource("payment for order", order_id)
        return payment

    def refund(self, order_id: int) -> PaymentView:
        payment = self.get(order_id)
        if payment.status == PaymentStatus.REFUNDED:
            return payment
        if payment.status != PaymentStatus.SUCCESS:
            raise BusinessRuleViolation(
                "Only a successful payment can be refunded",
                details={"reason": "invalid_payment_state", "order_id": order_id},
            )
        refunded = replace(payment, status=PaymentStatus.REFUNDED)
        self.rows[order_id] = refunded
        return refunded


class FakeNotifications:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.placed: list[dict[str, object]] = []
        self.cancelled: list[dict[str, object]] = []

    def order_placed(self, **payload: object) -> None:
        if self.fail:
            raise RemoteUnavailableError("notifications", "connection failed")
        self.placed.append(payload)

    def order_cancelled(self, **payload: object) -> None:
        if self.fail:
            raise RemoteUnavailableError("notifications", "connection failed")
        self.cancelled.append(payload)


class FakeRemotes:
    """A small bundle mirroring ``ordering_service.remotes.Remotes``."""

    def __init__(self) -> None:
        self.customers = FakeCustomers()
        self.catalog = FakeCatalog()
        self.payments = FakePayments()
        self.notifications = FakeNotifications()

    @property
    def remotes(self):
        from ordering_service.remotes import Remotes

        return Remotes(
            customers=self.customers,
            catalog=self.catalog,
            payments=self.payments,
            notifications=self.notifications,
        )
