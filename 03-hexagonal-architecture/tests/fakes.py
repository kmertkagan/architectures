"""In-memory test doubles for the application ports.

These fakes prove the architecture's main promise: use cases can be tested
without SQLAlchemy, FastAPI or a database. They also implement transaction-like
rollback by snapshotting their own state.
"""

from __future__ import annotations

import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone

from app.core.application.common import PageResult
from app.core.ports.driven import PaymentResult
from app.core.domain.entities.cart import Cart
from app.core.domain.entities.customer import Customer
from app.core.domain.entities.notification import Notification
from app.core.domain.entities.order import Order
from app.core.domain.entities.payment import Payment
from app.core.domain.entities.product import Product
from app.core.domain.enums import NotificationStatus, NotificationType, OrderStatus
from app.core.domain.value_objects import Email

_EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


class FakeClock:
    """Deterministic clock so ordering and timestamps are reproducible."""

    def __init__(self) -> None:
        self._now = _EPOCH

    def now(self) -> datetime:
        self._now = self._now + timedelta(seconds=1)
        return self._now


class _SnapshotRepo:
    """Snapshots only mutable state, so repositories can reference each other.

    The SQLAlchemy adapters reload rows on every query, which is what keeps a
    cart's product snapshot or an order's payment current. The fakes reproduce
    that by rehydrating cross-repository references on read, so their ``rows``
    and ``next_id`` are the only fields a rollback has to restore.
    """

    _STATE_KEYS = ("rows", "next_id")

    def dump(self) -> dict:
        return {
            key: deepcopy(getattr(self, key))
            for key in self._STATE_KEYS
            if hasattr(self, key)
        }

    def load(self, data: dict) -> None:
        for key, value in data.items():
            setattr(self, key, deepcopy(value))


class InMemoryCustomerRepository(_SnapshotRepo):
    def __init__(self) -> None:
        self.rows: dict[int, Customer] = {}
        self.next_id = 1

    def get(self, customer_id: int) -> Customer | None:
        row = self.rows.get(customer_id)
        return deepcopy(row) if row is not None else None

    def get_by_email(self, email: Email) -> Customer | None:
        for row in self.rows.values():
            if row.email.value == email.value:
                return deepcopy(row)
        return None

    def add(self, customer: Customer) -> None:
        customer.id = self.next_id
        self.next_id += 1
        self.rows[customer.id] = deepcopy(customer)

    def save(self, customer: Customer) -> None:
        assert customer.id is not None
        self.rows[customer.id] = deepcopy(customer)


class InMemoryProductRepository(_SnapshotRepo):
    def __init__(self) -> None:
        self.rows: dict[int, Product] = {}
        self.next_id = 1

    def get(self, product_id: int) -> Product | None:
        row = self.rows.get(product_id)
        return deepcopy(row) if row is not None else None

    def list(
        self,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> PageResult[Product]:
        rows = [deepcopy(row) for row in self.rows.values()]
        if search:
            needle = search.lower()
            rows = [row for row in rows if needle in row.name.lower()]
        if is_active is not None:
            rows = [row for row in rows if row.is_active is is_active]
        rows.sort(key=lambda row: row.id or 0)
        return PageResult(items=rows[offset : offset + limit], total=len(rows))

    def add(self, product: Product) -> None:
        product.id = self.next_id
        self.next_id += 1
        self.rows[product.id] = deepcopy(product)

    def save(self, product: Product) -> None:
        assert product.id is not None
        self.rows[product.id] = deepcopy(product)

    def reserve_stock(self, product_id: int, quantity: int) -> bool:
        row = self.rows.get(product_id)
        if row is None or not row.is_active or row.stock_quantity < quantity:
            return False
        row.stock_quantity -= quantity
        return True

    def release_stock(self, product_id: int, quantity: int) -> None:
        row = self.rows.get(product_id)
        if row is not None:
            row.stock_quantity += quantity


class InMemoryCartRepository(_SnapshotRepo):
    def __init__(self, products: InMemoryProductRepository) -> None:
        self.products = products
        self.rows: dict[int, Cart] = {}
        self.next_id = 1

    def get_by_customer(self, customer_id: int) -> Cart | None:
        row = self.rows.get(customer_id)
        if row is None:
            return None
        cart = deepcopy(row)
        # Rehydrate each line from the product repository, like a JOIN would.
        for item in cart.items:
            product = self.products.get(item.product_id or 0)
            if product is not None:
                item.product = product
        return cart

    def create_for_customer(self, customer_id: int) -> Cart:
        cart = Cart(
            id=self.next_id,
            customer_id=customer_id,
            items=[],
            created_at=_EPOCH,
            updated_at=_EPOCH,
        )
        self.next_id += 1
        self.rows[customer_id] = deepcopy(cart)
        return cart

    def save(self, cart: Cart) -> None:
        self.rows[cart.customer_id] = deepcopy(cart)


class InMemoryOrderRepository(_SnapshotRepo):
    def __init__(self, payments: InMemoryPaymentRepository) -> None:
        self.payments = payments
        self.rows: dict[int, Order] = {}
        self.next_id = 1

    def add(self, order: Order) -> None:
        order.id = self.next_id
        self.next_id += 1
        self.rows[order.id] = deepcopy(order)

    def _hydrate(self, order: Order) -> Order:
        # Payments are stored separately, exactly like their own table. Reload
        # the latest row so a refund is visible through the order aggregate.
        if order.payment is not None and order.payment.id is not None:
            latest = self.payments.rows.get(order.payment.id)
            if latest is not None:
                order.payment = deepcopy(latest)
        return order

    def get(self, order_id: int) -> Order | None:
        row = self.rows.get(order_id)
        return self._hydrate(deepcopy(row)) if row is not None else None

    def list_by_customer(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> PageResult[Order]:
        rows = [
            self._hydrate(deepcopy(row))
            for row in self.rows.values()
            if row.customer_id == customer_id
            and (status is None or row.status == status)
        ]
        rows.sort(
            key=lambda row: (row.created_at or _EPOCH, row.id or 0), reverse=True
        )
        return PageResult(items=rows[offset : offset + limit], total=len(rows))

    def try_transition(
        self,
        order_id: int,
        *,
        expected: OrderStatus,
        target: OrderStatus,
        cancelled_at: datetime | None = None,
    ) -> bool:
        row = self.rows.get(order_id)
        if row is None or row.status != expected:
            return False
        row.status = target
        if cancelled_at is not None:
            row.cancelled_at = cancelled_at
        row.updated_at = cancelled_at or datetime.now(timezone.utc)
        return True

    def save(self, order: Order) -> None:
        assert order.id is not None
        self.rows[order.id] = deepcopy(order)


class InMemoryPaymentRepository(_SnapshotRepo):
    def __init__(self) -> None:
        self.rows: dict[int, Payment] = {}
        self.next_id = 1

    def add(self, payment: Payment) -> None:
        payment.id = self.next_id
        self.next_id += 1
        self.rows[payment.id] = deepcopy(payment)

    def save(self, payment: Payment) -> None:
        assert payment.id is not None
        self.rows[payment.id] = deepcopy(payment)


class InMemoryNotificationRepository(_SnapshotRepo):
    def __init__(self) -> None:
        self.rows: dict[int, Notification] = {}
        self.next_id = 1

    def add(self, notification: Notification) -> None:
        notification.id = self.next_id
        self.next_id += 1
        self.rows[notification.id] = deepcopy(notification)

    def list_by_customer(
        self, customer_id: int, *, limit: int, offset: int
    ) -> PageResult[Notification]:
        rows = [
            deepcopy(row)
            for row in self.rows.values()
            if row.customer_id == customer_id
        ]
        rows.sort(key=lambda row: (row.created_at, row.id or 0), reverse=True)
        return PageResult(items=rows[offset : offset + limit], total=len(rows))


class InMemoryUnitOfWork:
    """A UoW whose rollback restores the last committed snapshot."""

    def __init__(self) -> None:
        self.customers = InMemoryCustomerRepository()
        self.products = InMemoryProductRepository()
        self.payments = InMemoryPaymentRepository()
        self.carts = InMemoryCartRepository(self.products)
        self.orders = InMemoryOrderRepository(self.payments)
        self.notifications = InMemoryNotificationRepository()
        self.commits = 0
        self.rollbacks = 0
        self._snapshot = self._dump()

    def _repositories(self) -> dict[str, _SnapshotRepo]:
        return {
            "customers": self.customers,
            "products": self.products,
            "carts": self.carts,
            "orders": self.orders,
            "payments": self.payments,
            "notifications": self.notifications,
        }

    def _dump(self) -> dict[str, dict]:
        return {name: repo.dump() for name, repo in self._repositories().items()}

    def commit(self) -> None:
        self.commits += 1
        self._snapshot = self._dump()

    def rollback(self) -> None:
        self.rollbacks += 1
        for name, data in self._snapshot.items():
            self._repositories()[name].load(data)

    def close(self) -> None:
        pass


class FakePaymentGateway:
    provider_name = "simulated"
    DECLINE_CARD_SUFFIX = "0002"

    def __init__(self) -> None:
        self.charges: list[dict] = []
        self.refunds: list[dict] = []
        self._sequence = 0

    def charge(
        self,
        *,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentResult:
        self.charges.append(
            {
                "amount_cents": amount_cents,
                "card_number": card_number,
                "card_holder": card_holder,
                "order_reference": order_reference,
            }
        )
        digits = re.sub(r"\D", "", card_number)
        if amount_cents <= 0:
            return PaymentResult(success=False, failure_reason="invalid_amount")
        if digits.endswith(self.DECLINE_CARD_SUFFIX):
            return PaymentResult(success=False, failure_reason="card_declined")
        self._sequence += 1
        return PaymentResult(success=True, reference=f"SIM-FAKE{self._sequence:06d}")

    def refund(self, *, provider_reference: str | None, amount_cents: int) -> bool:
        self.refunds.append(
            {
                "provider_reference": provider_reference,
                "amount_cents": amount_cents,
            }
        )
        return True


class RecordingNotificationSender:
    """Composes notifications without touching a database or network."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.sent: list[Notification] = []

    def send_order_created(
        self, *, customer: Customer, order: Order
    ) -> Notification:
        return self._record(
            customer=customer,
            order=order,
            notification_type=NotificationType.ORDER_CREATED,
            subject=f"Your order #{order.id} is confirmed",
            body=f"Hello {customer.name}, total {order.total.format()}",
        )

    def send_order_cancelled(
        self, *, customer: Customer, order: Order
    ) -> Notification:
        return self._record(
            customer=customer,
            order=order,
            notification_type=NotificationType.ORDER_CANCELLED,
            subject=f"Your order #{order.id} has been cancelled",
            body=f"Hello {customer.name}, refunded {order.total.format()}",
        )

    def _record(
        self,
        *,
        customer: Customer,
        order: Order,
        notification_type: NotificationType,
        subject: str,
        body: str,
    ) -> Notification:
        notification = Notification(
            id=None,
            customer_id=customer.id or 0,
            order_id=order.id,
            type=notification_type,
            channel="email",
            recipient=customer.email,
            subject=subject,
            body=body,
            status=NotificationStatus.SENT,
            created_at=self.clock.now(),
        )
        self.sent.append(notification)
        return notification
