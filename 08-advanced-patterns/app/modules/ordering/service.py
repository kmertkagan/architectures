"""Ordering module service: carts, checkout, cancellation and fulfilment.

This is the only service that talks to several modules. Every cross-module call
goes through a published contract:

* customers -> read the buyer and the notification recipient;
* catalog   -> read product facts and reserve/release stock atomically.

Notifications are no longer a synchronous dependency. Checkout and cancellation
append an integration event to the request-scoped collector; the composition
root publishes it only after the database transaction commits. The notification
consumer then writes its own record in its own transaction.

The service never commits and never talks to a broker.
"""

from __future__ import annotations

import logging
from uuid import uuid4

from app.messaging.events import (
    EventCollector,
    OrderCancelled,
    OrderLinePayload,
    OrderPlaced,
)
from app.modules.catalog.contract import Catalog, ProductSnapshot
from app.modules.customers.contract import Customers
from app.modules.ordering.contract import (
    CartItemSnapshot,
    CartSnapshot,
    CheckoutResult,
    OrderItemSnapshot,
    Ordering,
    OrderSnapshot,
    OrderStatus,
    PaymentSnapshot,
    PaymentStatus,
)
from app.modules.ordering.domain import Cart, Order, OrderLineInput, Payment
from app.modules.ordering.payments import PaymentGateway
from app.modules.ordering.repository import (
    CartRepository,
    OrderRepository,
    PaymentRepository,
)
from app.shared.clock import Clock
from app.shared.errors import BusinessRuleViolation, ConflictError, NotFoundError
from app.shared.pagination import PageResult

logger = logging.getLogger(__name__)


class OrderingService(Ordering):
    def __init__(
        self,
        *,
        carts: CartRepository,
        orders: OrderRepository,
        payments: PaymentRepository,
        customers: Customers,
        catalog: Catalog,
        events: EventCollector,
        gateway: PaymentGateway,
        clock: Clock,
    ) -> None:
        self.carts = carts
        self.orders = orders
        self.payments = payments
        self.customers = customers
        self.catalog = catalog
        self.events = events
        self.gateway = gateway
        self.clock = clock

    # --- cart --------------------------------------------------------------

    def get_cart(self, customer_id: int) -> CartSnapshot:
        self.customers.get(customer_id)
        cart = self.carts.get_by_customer(customer_id)
        if cart is None:
            # The cart is created lazily so creating a customer stays a purely
            # customer-module concern.
            cart = self.carts.create_for_customer(customer_id)
        return self._cart_snapshot(cart)

    def add_cart_item(
        self, customer_id: int, product_id: int, quantity: int
    ) -> CartSnapshot:
        self.customers.get(customer_id)
        cart = self.carts.get_by_customer(customer_id)
        if cart is None:
            cart = self.carts.create_for_customer(customer_id)

        product = self.catalog.get_product(product_id)
        existing = cart.find_item(product_id)
        requested = quantity + (existing.quantity if existing is not None else 0)
        self._ensure_available(product, requested)

        cart.add_item(product_id, quantity, self.clock.now())
        self.carts.save(cart)
        return self._cart_snapshot(cart)

    def update_cart_item(
        self, customer_id: int, product_id: int, quantity: int
    ) -> CartSnapshot:
        self.customers.get(customer_id)
        cart = self._require_cart(customer_id)
        if cart.find_item(product_id) is None:
            raise NotFoundError.for_resource("cart item", product_id)

        product = self.catalog.get_product(product_id)
        self._ensure_available(product, quantity)
        cart.change_quantity(product_id, quantity, self.clock.now())
        self.carts.save(cart)
        return self._cart_snapshot(cart)

    def remove_cart_item(
        self, customer_id: int, product_id: int
    ) -> CartSnapshot:
        self.customers.get(customer_id)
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
        customer = self.customers.get(customer_id)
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

        # Reserve stock with conditional UPDATEs. If any item loses the race,
        # the exception rolls the whole request transaction back.
        for line in lines:
            if not self.catalog.reserve_stock(line.product_id, line.quantity):
                raise ConflictError(
                    f"Not enough stock for '{line.product_name}' anymore",
                    details={
                        "reason": "insufficient_stock",
                        "product_id": line.product_id,
                        "requested": line.quantity,
                    },
                )

        payment = Payment.create_pending(
            order_id=order.id,
            amount=order.total,
            provider=self.gateway.provider_name,
            now=now,
        )
        self.payments.add(payment)
        order.attach_payment(payment)

        # In a real system this network call must not run inside a database
        # transaction. It is simulated here, and Phase 5 addresses the risk.
        result = self.gateway.charge(
            amount_cents=order.total.cents,
            card_number=card_number,
            card_holder=card_holder,
            order_reference=f"ORDER-{order.id}",
        )

        if not result.success:
            reason = result.failure_reason or "declined"
            payment.mark_failed(reason, now)
            order.mark_payment_failed(now)
            for line in lines:
                self.catalog.release_stock(line.product_id, line.quantity)
            self.orders.save(order)
            self.payments.save(payment)

            # Return normally: the request transaction must commit the failed
            # payment record. The HTTP edge maps ``declined`` to 402.
            return CheckoutResult(
                order=self._order_snapshot(order), declined=True, reason=reason
            )

        payment.mark_succeeded(result.reference or "", now)
        order.mark_confirmed(now)
        self.orders.save(order)
        self.payments.save(payment)

        cart.clear(now)
        self.carts.save(cart)
        self.events.add(
            OrderPlaced(
                event_id=uuid4().hex,
                occurred_at=now,
                order_id=order.id,
                customer_id=customer.id,
                customer_name=customer.name,
                recipient=customer.email,
                amount_cents=order.total.cents,
                items=tuple(
                    OrderLinePayload(
                        product_id=item.product_id,
                        product_name=item.product_name,
                        quantity=item.quantity,
                        unit_price_cents=item.unit_price.cents,
                        line_total_cents=item.line_total.cents,
                    )
                    for item in order.items
                ),
            )
        )

        logger.info("Order %s confirmed for customer %s", order.id, customer.id)
        return CheckoutResult(order=self._order_snapshot(order), declined=False)

    # --- orders ------------------------------------------------------------

    def get_order(self, order_id: int) -> OrderSnapshot:
        order = self.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)
        return self._order_snapshot(order)

    def list_orders(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> PageResult[OrderSnapshot]:
        self.customers.get(customer_id)
        page = self.orders.list_by_customer(
            customer_id, limit=limit, offset=offset, status=status
        )
        return PageResult(
            items=[self._order_snapshot(order) for order in page.items],
            total=page.total,
        )

    def cancel_order(self, order_id: int) -> OrderSnapshot:
        order = self.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)

        now = self.clock.now()
        order.cancel(now)
        customer = self.customers.get(order.customer_id)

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

        for item in order.items:
            self.catalog.release_stock(item.product_id, item.quantity)

        payment = order.payment
        refunded = False
        if payment is not None and payment.status == PaymentStatus.SUCCESS:
            self.gateway.refund(
                provider_reference=payment.provider_reference,
                amount_cents=payment.amount.cents,
            )
            payment.mark_refunded(now)
            self.payments.save(payment)
            refunded = True

        self.events.add(
            OrderCancelled(
                event_id=uuid4().hex,
                occurred_at=now,
                order_id=order_id,
                customer_id=customer.id,
                customer_name=customer.name,
                recipient=customer.email,
                amount_cents=order.total.cents,
                refunded=refunded,
            )
        )
        return self._order_snapshot(order)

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
        return self._order_snapshot(order)

    # --- helpers -----------------------------------------------------------

    def _require_cart(self, customer_id: int) -> Cart:
        cart = self.carts.get_by_customer(customer_id)
        if cart is None:
            raise NotFoundError.for_resource("cart", customer_id)
        return cart

    def _checkout_lines(self, cart: Cart) -> list[OrderLineInput]:
        lines: list[OrderLineInput] = []
        for item in cart.items:
            product = self.catalog.find_product(item.product_id)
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
    def _ensure_available(product: ProductSnapshot, requested: int) -> None:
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

    def _cart_snapshot(self, cart: Cart) -> CartSnapshot:
        if cart.id is None or cart.created_at is None or cart.updated_at is None:
            raise ValueError("Cannot snapshot an unsaved cart")

        items: list[CartItemSnapshot] = []
        total_cents = 0
        for item in cart.items:
            # Product facts are read through the catalog contract. The cart
            # table stores only the product ID and quantity.
            product = self.catalog.find_product(item.product_id)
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

    @staticmethod
    def _order_snapshot(order: Order) -> OrderSnapshot:
        if order.id is None or order.created_at is None or order.updated_at is None:
            raise ValueError("Cannot snapshot an unsaved order")

        payment = order.payment
        payment_snapshot = (
            PaymentSnapshot(
                status=payment.status,
                provider=payment.provider,
                provider_reference=payment.provider_reference,
                failure_reason=payment.failure_reason,
                amount_cents=payment.amount.cents,
                created_at=payment.created_at,
            )
            if payment is not None
            else None
        )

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
            payment=payment_snapshot,
            created_at=order.created_at,
            updated_at=order.updated_at,
            cancelled_at=order.cancelled_at,
        )
