"""Ordering application service: carts, checkout, cancellation and fulfilment.

This service orchestrates a distributed workflow. It owns carts and orders, and
it calls four peers over their published HTTP APIs:

* customers    -> who is buying and where the e-mail goes;
* catalog      -> product facts and atomic stock reservations;
* payments     -> the charge, its state and the refund;
* notifications -> simulated e-mails after the local commit.

Checkout is not a distributed transaction. It is a sequence of local writes and
remote calls with explicit compensation when a step fails:

```text
1. read customer and products           (remote reads)
2. insert PENDING order                 (local, not committed)
3. reserve each line                    (remote writes, compensable)
4. charge the payment                   (remote write)
5. decline: release stock, mark PAYMENT_FAILED, commit
   success: mark CONFIRMED, clear cart, commit
6. after commit: call notifications     (best effort)
```

Every gap in that sequence is real and is named in the README: a crash between
charge and commit can leave a charge without an order, and a failed notification
call leaves an order without an e-mail. Phase 8 adds saga, outbox and
idempotency.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from ordering_service.clock import Clock
from ordering_service.domain import Cart, Order, OrderLineInput, OrderStatus
from ordering_service.errors import (
    BusinessRuleViolation,
    ConflictError,
    NotFoundError,
)
from ordering_service.hooks import AfterCommit
from ordering_service.remotes import (
    CustomerView,
    PaymentStatus,
    PaymentView,
    ProductView,
    Remotes,
)
from ordering_service.repository import CartRepository, OrderRepository
from ordering_service.values import PageResult

logger = logging.getLogger(__name__)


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
class OrderSnapshot:
    id: int
    customer_id: int
    status: OrderStatus
    total_cents: int
    items: list[OrderItemSnapshot]
    payment: PaymentView | None
    created_at: datetime
    updated_at: datetime
    cancelled_at: datetime | None


@dataclass(frozen=True, slots=True)
class CheckoutResult:
    """Checkout reports a decline as a value, not an exception.

    The ordering transaction must commit the ``PAYMENT_FAILED`` order, so the
    service returns normally and the HTTP edge maps ``declined`` to 402.
    """

    order: OrderSnapshot
    declined: bool
    reason: str | None = None


class OrderingService:
    def __init__(
        self,
        *,
        carts: CartRepository,
        orders: OrderRepository,
        remotes: Remotes,
        hooks: AfterCommit,
        clock: Clock,
    ) -> None:
        self.carts = carts
        self.orders = orders
        self.remotes = remotes
        self.hooks = hooks
        self.clock = clock

    # --- cart --------------------------------------------------------------

    def get_cart(self, customer_id: int) -> CartSnapshot:
        self.remotes.customers.get(customer_id)
        cart = self.carts.get_by_customer(customer_id)
        if cart is None:
            # The cart is created lazily so creating a customer remains a
            # customers-service concern.
            cart = self.carts.create_for_customer(customer_id)
        return self._cart_snapshot(cart)

    def add_cart_item(
        self, customer_id: int, product_id: int, quantity: int
    ) -> CartSnapshot:
        self.remotes.customers.get(customer_id)
        cart = self.carts.get_by_customer(customer_id)
        if cart is None:
            cart = self.carts.create_for_customer(customer_id)

        product = self.remotes.catalog.get_product(product_id)
        existing = cart.find_item(product_id)
        requested = quantity + (existing.quantity if existing is not None else 0)
        self._ensure_available(product, requested)

        cart.add_item(product_id, quantity, self.clock.now())
        self.carts.save(cart)
        return self._cart_snapshot(cart)

    def update_cart_item(
        self, customer_id: int, product_id: int, quantity: int
    ) -> CartSnapshot:
        self.remotes.customers.get(customer_id)
        cart = self._require_cart(customer_id)
        if cart.find_item(product_id) is None:
            raise NotFoundError.for_resource("cart item", product_id)

        product = self.remotes.catalog.get_product(product_id)
        self._ensure_available(product, quantity)
        cart.change_quantity(product_id, quantity, self.clock.now())
        self.carts.save(cart)
        return self._cart_snapshot(cart)

    def remove_cart_item(
        self, customer_id: int, product_id: int
    ) -> CartSnapshot:
        self.remotes.customers.get(customer_id)
        cart = self._require_cart(customer_id)
        if cart.find_item(product_id) is None:
            raise NotFoundError.for_resource("cart item", product_id)
        cart.remove_item(product_id, self.clock.now())
        self.carts.save(cart)
        return self._cart_snapshot(cart)

    # --- checkout ----------------------------------------------------------

    def checkout(
        self, customer_id: int, *, card_number: str, card_holder: str
    ) -> CheckoutResult:
        customer = self.remotes.customers.get(customer_id)
        cart = self.carts.get_by_customer(customer_id)
        if cart is None or not cart.items:
            raise ConflictError(
                "Cart is empty",
                details={"reason": "empty_cart", "customer_id": customer_id},
            )

        lines = self._checkout_lines(cart)
        now = self.clock.now()
        order = Order.create(customer_id=customer_id, lines=lines, now=now)
        self.orders.add(order)
        assert order.id is not None

        # Remote reservations are not part of the local transaction. Every
        # reservation made before a failure must be compensated explicitly.
        reserved: list[OrderLineInput] = []
        try:
            for line in lines:
                if not self.remotes.catalog.reserve(line.product_id, line.quantity):
                    raise ConflictError(
                        f"Not enough stock for '{line.product_name}' anymore",
                        details={
                            "reason": "insufficient_stock",
                            "product_id": line.product_id,
                            "requested": line.quantity,
                        },
                    )
                reserved.append(line)
        except Exception:
            self._release_reserved(reserved)
            raise

        try:
            payment = self.remotes.payments.charge(
                order_id=order.id,
                amount_cents=order.total.cents,
                card_number=card_number,
                card_holder=card_holder,
                order_reference=f"ORDER-{order.id}",
            )
        except Exception:
            # The charge did not happen (or its outcome is unknown). Release
            # stock and let the request transaction roll back the pending order.
            self._release_reserved(reserved)
            raise

        if payment.status != PaymentStatus.SUCCESS:
            self._release_reserved(reserved)
            order.mark_payment_failed(now)
            self.orders.save(order)
            return CheckoutResult(
                order=self._order_snapshot(order, payment),
                declined=True,
                reason=payment.failure_reason or "declined",
            )

        order.mark_confirmed(now)
        self.orders.save(order)
        cart.clear(now)
        self.carts.save(cart)
        self._schedule_order_placed(customer, order)

        logger.info(
            "Order %s confirmed for customer %s across four services",
            order.id,
            customer.id,
        )
        return CheckoutResult(
            order=self._order_snapshot(order, payment), declined=False
        )

    # --- orders ------------------------------------------------------------

    def get_order(self, order_id: int) -> OrderSnapshot:
        order = self.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)
        return self._order_snapshot(order, self._fetch_payment(order_id))

    def list_orders(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> PageResult[OrderSnapshot]:
        self.remotes.customers.get(customer_id)
        page = self.orders.list_by_customer(
            customer_id, limit=limit, offset=offset, status=status
        )
        # One remote read per order. This is the visible cost of splitting the
        # payment read model into another service; a cache or local projection
        # would remove it (Phase 7/8 material).
        return PageResult(
            items=[
                self._order_snapshot(order, self._fetch_payment(order.id))
                for order in page.items
            ],
            total=page.total,
        )

    def cancel_order(self, order_id: int) -> OrderSnapshot:
        order = self.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)

        now = self.clock.now()
        order.cancel(now)  # validates CONFIRMED in memory, raises 409 otherwise

        payment = self._fetch_payment(order_id)
        transitioned = self.orders.try_transition(
            order_id,
            expected=OrderStatus.CONFIRMED,
            target=OrderStatus.CANCELLED,
            cancelled_at=now,
        )
        if not transitioned:
            raise ConflictError(
                "Order status changed concurrently; retry the request",
                details={"reason": "concurrent_update", "order_id": order_id},
            )

        refunded = False
        if payment is not None and payment.status == PaymentStatus.SUCCESS:
            payment = self.remotes.payments.refund(order_id)
            refunded = True

        # Remote release after refund. Both calls are irreversible; if the
        # second one fails the request rolls back locally and a compensation
        # gap remains. That gap is the honest cost of no saga.
        for item in order.items:
            self.remotes.catalog.release(item.product_id, item.quantity)

        customer = self.remotes.customers.get(order.customer_id)
        self._schedule_order_cancelled(customer, order)

        logger.info(
            "Order %s cancelled; refunded=%s; stock released in catalog",
            order_id,
            refunded,
        )
        return self._order_snapshot(order, payment)

    def update_order_status(
        self, order_id: int, status: OrderStatus
    ) -> OrderSnapshot:
        order = self.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)

        expected = order.status
        order.transition_to(status, self.clock.now())

        transitioned = self.orders.try_transition(
            order_id, expected=expected, target=status
        )
        if not transitioned:
            raise ConflictError(
                "Order status changed concurrently; retry the request",
                details={"reason": "concurrent_update", "order_id": order_id},
            )
        return self._order_snapshot(order, self._fetch_payment(order_id))

    # --- helpers -----------------------------------------------------------

    def _require_cart(self, customer_id: int) -> Cart:
        cart = self.carts.get_by_customer(customer_id)
        if cart is None:
            raise NotFoundError.for_resource("cart", customer_id)
        return cart

    def _checkout_lines(self, cart: Cart) -> list[OrderLineInput]:
        lines: list[OrderLineInput] = []
        for item in cart.items:
            try:
                product = self.remotes.catalog.get_product(item.product_id)
            except NotFoundError:
                product = None
            if product is None or not product.is_active:
                raise ConflictError(
                    "A product in the cart is no longer available",
                    details={
                        "reason": "product_unavailable",
                        "product_id": item.product_id,
                    },
                )
            if item.quantity > product.stock_quantity:
                raise ConflictError(
                    f"Only {product.stock_quantity} unit(s) of "
                    f"'{product.name}' are available",
                    details={
                        "reason": "insufficient_stock",
                        "product_id": item.product_id,
                        "requested": item.quantity,
                        "available": product.stock_quantity,
                    },
                )
            lines.append(
                OrderLineInput(
                    product_id=item.product_id,
                    product_name=product.name,
                    unit_price_cents=product.price_cents,
                    quantity=item.quantity,
                )
            )
        return lines

    @staticmethod
    def _ensure_available(product: ProductView, requested: int) -> None:
        if not product.is_active:
            raise BusinessRuleViolation(
                "Product is not available for purchase",
                details={
                    "reason": "product_unavailable",
                    "product_id": product.id,
                },
            )
        if requested > product.stock_quantity:
            raise BusinessRuleViolation(
                f"Only {product.stock_quantity} unit(s) of "
                f"'{product.name}' are available",
                details={
                    "reason": "insufficient_stock",
                    "product_id": product.id,
                    "requested": requested,
                    "available": product.stock_quantity,
                },
            )

    def _release_reserved(self, lines: list[OrderLineInput]) -> None:
        for line in lines:
            try:
                self.remotes.catalog.release(line.product_id, line.quantity)
            except Exception:  # noqa: BLE001 - compensation must keep going
                logger.exception(
                    "Failed to release stock for product %s; manual repair needed",
                    line.product_id,
                )

    def _fetch_payment(self, order_id: int) -> PaymentView | None:
        try:
            return self.remotes.payments.get(order_id)
        except NotFoundError:
            return None

    def _schedule_order_placed(
        self, customer: CustomerView, order: Order
    ) -> None:
        payload = self._email_payload(customer, order)
        self.hooks.add(
            lambda: self.remotes.notifications.order_placed(**payload)
        )

    def _schedule_order_cancelled(
        self, customer: CustomerView, order: Order
    ) -> None:
        payload = self._email_payload(customer, order)
        self.hooks.add(
            lambda: self.remotes.notifications.order_cancelled(**payload)
        )

    @staticmethod
    def _email_payload(
        customer: CustomerView, order: Order
    ) -> dict[str, object]:
        return {
            "order_id": order.id,
            "customer_id": customer.id,
            "customer_name": customer.name,
            "recipient": customer.email,
            "amount_cents": order.total.cents,
        }

    def _cart_snapshot(self, cart: Cart) -> CartSnapshot:
        if cart.id is None or cart.created_at is None or cart.updated_at is None:
            raise ValueError("Cannot snapshot an unsaved cart")

        items: list[CartItemSnapshot] = []
        total_cents = 0
        for item in cart.items:
            product = self._find_product(item.product_id)
            if product is None:
                name = "(unavailable product)"
                unit_price_cents = 0
            else:
                name = product.name
                unit_price_cents = product.price_cents
            line_total_cents = unit_price_cents * item.quantity
            total_cents += line_total_cents
            items.append(
                CartItemSnapshot(
                    product_id=item.product_id,
                    product_name=name,
                    quantity=item.quantity,
                    unit_price_cents=unit_price_cents,
                    line_total_cents=line_total_cents,
                )
            )

        return CartSnapshot(
            id=cart.id,
            customer_id=cart.customer_id,
            items=items,
            total_cents=total_cents,
            created_at=cart.created_at,
            updated_at=cart.updated_at,
        )

    def _find_product(self, product_id: int) -> ProductView | None:
        try:
            return self.remotes.catalog.get_product(product_id)
        except NotFoundError:
            return None

    @staticmethod
    def _order_snapshot(
        order: Order, payment: PaymentView | None
    ) -> OrderSnapshot:
        if order.id is None or order.created_at is None or order.updated_at is None:
            raise ValueError("Cannot snapshot an unsaved order")
        return OrderSnapshot(
            id=order.id,
            customer_id=order.customer_id,
            status=order.status,
            total_cents=order.total.cents,
            items=[
                OrderItemSnapshot(
                    product_id=item.product_id,
                    product_name=item.product_name,
                    quantity=item.quantity,
                    unit_price_cents=item.unit_price.cents,
                    line_total_cents=item.line_total.cents,
                )
                for item in order.items
            ],
            payment=payment,
            created_at=order.created_at,
            updated_at=order.updated_at,
            cancelled_at=order.cancelled_at,
        )
