"""Command handlers: the write side of CQRS.

Every public method mutates the normalized write model and returns a DTO. No
method reads the read database and no method commits; the command scope owns
the transaction and runs the projector after commit.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from app.contracts import (
    CartItemView,
    CartView,
    CheckoutResult,
    CustomerView,
    OrderItemView,
    OrderStatus,
    OrderView,
    PaymentStatus,
    PaymentView,
    ProductView,
)
from app.shared.clock import Clock
from app.shared.errors import (
    BusinessRuleViolation,
    ConflictError,
    NotFoundError,
)
from app.shared.money import Email, Money
from app.shared.updates import UNSET, UnsetType
from app.write.domain import Cart, Customer, Order, OrderLineInput, Payment, Product
from app.write.events import Aggregate, ProjectionEvent
from app.write.notifications import order_cancelled_email, order_created_email
from app.write.payments import PaymentGateway
from app.write.repositories import (
    CartRepository,
    CustomerRepository,
    NotificationRepository,
    OrderRepository,
    PaymentRepository,
    ProductRepository,
)

logger = logging.getLogger(__name__)


class CommandHandlers:
    """All write operations in one place, wired to one write session."""

    def __init__(
        self,
        *,
        session,
        customers: CustomerRepository,
        products: ProductRepository,
        carts: CartRepository,
        orders: OrderRepository,
        payments: PaymentRepository,
        notifications: NotificationRepository,
        gateway: PaymentGateway,
        clock: Clock,
    ) -> None:
        self.session = session
        self.customers = customers
        self.products = products
        self.carts = carts
        self.orders = orders
        self.payments = payments
        self.notifications = notifications
        self.gateway = gateway
        self.clock = clock
        self._events: list[ProjectionEvent] = []

    # ------------------------------------------------------------------
    # Customers
    # ------------------------------------------------------------------

    def create_customer(
        self, *, name: str, email: str, phone: str | None = None
    ) -> CustomerView:
        address = Email(email)
        if self.customers.get_by_email(address) is not None:
            raise ConflictError(
                "A customer with this email already exists",
                details={"reason": "email_already_exists", "email": address.value},
            )

        customer = Customer.create(
            name=name, email=address, phone=phone, now=self.clock.now()
        )
        self.customers.add(customer)
        assert customer.id is not None

        # The cart is created eagerly so a GET never has to write. This is a
        # write-side decision, not a read-side workaround: a command owns the
        # mutation and the read model only reflects it afterwards.
        self.carts.create_for_customer(customer.id)

        self._record(Aggregate.CUSTOMER, customer.id)
        self._record(Aggregate.CART, customer.id)
        return self._customer_view(customer)

    def update_customer(
        self,
        customer_id: int,
        *,
        name: str | UnsetType = UNSET,
        email: str | UnsetType = UNSET,
        phone: str | None | UnsetType = UNSET,
    ) -> CustomerView:
        customer = self.customers.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)

        now = self.clock.now()
        if not isinstance(name, UnsetType):
            customer.rename(name, now)
        if not isinstance(email, UnsetType):
            address = Email(email)
            existing = self.customers.get_by_email(address)
            if existing is not None and existing.id != customer_id:
                raise ConflictError(
                    "A customer with this email already exists",
                    details={
                        "reason": "email_already_exists",
                        "email": address.value,
                    },
                )
            customer.change_email(address, now)
        if not isinstance(phone, UnsetType):
            customer.change_phone(phone, now)

        self.customers.save(customer)
        self._record(Aggregate.CUSTOMER, customer_id)
        return self._customer_view(customer)

    # ------------------------------------------------------------------
    # Catalog
    # ------------------------------------------------------------------

    def create_product(
        self,
        *,
        name: str,
        description: str | None,
        price: Decimal,
        stock_quantity: int,
    ) -> ProductView:
        product = Product.create(
            name=name,
            description=description,
            price=Money.from_amount(price),
            stock_quantity=stock_quantity,
            now=self.clock.now(),
        )
        self.products.add(product)
        assert product.id is not None
        self._record(Aggregate.PRODUCT, product.id)
        return self._product_view(product)

    def update_product(
        self,
        product_id: int,
        *,
        name: str | UnsetType = UNSET,
        description: str | None | UnsetType = UNSET,
        price: Decimal | UnsetType = UNSET,
        is_active: bool | UnsetType = UNSET,
    ) -> ProductView:
        product = self.products.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)

        now = self.clock.now()
        if not isinstance(name, UnsetType):
            product.rename(name, now)
        if not isinstance(description, UnsetType):
            product.change_description(description, now)
        if not isinstance(price, UnsetType):
            product.change_price(Money.from_amount(price), now)
        if not isinstance(is_active, UnsetType):
            product.set_active(is_active, now)

        self.products.save(product)
        self._record(Aggregate.PRODUCT, product_id)
        return self._product_view(product)

    def set_product_stock(self, product_id: int, stock_quantity: int) -> ProductView:
        product = self.products.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        product.set_stock(stock_quantity, self.clock.now())
        self.products.save(product)
        self._record(Aggregate.PRODUCT, product_id)
        return self._product_view(product)

    # ------------------------------------------------------------------
    # Cart
    # ------------------------------------------------------------------

    def add_cart_item(
        self, customer_id: int, product_id: int, quantity: int
    ) -> CartView:
        self._require_customer(customer_id)
        cart = self._require_cart(customer_id)

        product = self._require_product(product_id)
        existing = cart.find_item(product_id)
        requested = quantity + (existing.quantity if existing is not None else 0)
        self._ensure_available(product, requested)

        cart.add_item(product_id, quantity, self.clock.now())
        self.carts.save(cart)
        self._record(Aggregate.CART, customer_id)
        return self._cart_view(cart)

    def update_cart_item(
        self, customer_id: int, product_id: int, quantity: int
    ) -> CartView:
        self._require_customer(customer_id)
        cart = self._require_cart(customer_id)
        if cart.find_item(product_id) is None:
            raise NotFoundError.for_resource("cart item", product_id)

        product = self._require_product(product_id)
        self._ensure_available(product, quantity)
        cart.change_quantity(product_id, quantity, self.clock.now())
        self.carts.save(cart)
        self._record(Aggregate.CART, customer_id)
        return self._cart_view(cart)

    def remove_cart_item(self, customer_id: int, product_id: int) -> CartView:
        self._require_customer(customer_id)
        cart = self._require_cart(customer_id)
        if cart.find_item(product_id) is None:
            raise NotFoundError.for_resource("cart item", product_id)
        cart.remove_item(product_id, self.clock.now())
        self.carts.save(cart)
        self._record(Aggregate.CART, customer_id)
        return self._cart_view(cart)

    # ------------------------------------------------------------------
    # Checkout and order lifecycle
    # ------------------------------------------------------------------

    def checkout(
        self, customer_id: int, *, card_number: str, card_holder: str
    ) -> CheckoutResult:
        customer = self._require_customer(customer_id)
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
        # the exception rolls the whole write transaction back.
        for line in lines:
            if not self.products.reserve_stock(line.product_id, line.quantity):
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

        result = self.gateway.charge(
            amount_cents=order.total.cents,
            card_number=card_number,
            card_holder=card_holder,
            order_reference=f"ORDER-{order.id}",
        )

        self._record(Aggregate.ORDER, order.id)
        for line in lines:
            self._record(Aggregate.PRODUCT, line.product_id)

        if not result.success:
            reason = result.failure_reason or "declined"
            payment.mark_failed(reason, now)
            order.mark_payment_failed(now)
            for line in lines:
                self.products.release_stock(line.product_id, line.quantity)
            self.orders.save(order)
            self.payments.save(payment)
            return CheckoutResult(
                order=self._order_view(order), declined=True, reason=reason
            )

        payment.mark_succeeded(result.reference or "", now)
        order.mark_confirmed(now)
        self.orders.save(order)
        self.payments.save(payment)

        cart.clear(now)
        self.carts.save(cart)
        self._record(Aggregate.CART, customer_id)

        notification = order_created_email(
            customer_id=customer.id,
            customer_name=customer.name,
            recipient=customer.email.value,
            order_id=order.id,
            amount_cents=order.total.cents,
            now=now,
        )
        self.notifications.add(notification)
        assert notification.id is not None
        self._record(Aggregate.NOTIFICATION, notification.id)

        logger.info("Order %s confirmed for customer %s", order.id, customer.id)
        return CheckoutResult(order=self._order_view(order), declined=False)

    def cancel_order(self, order_id: int) -> OrderView:
        order = self.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)

        now = self.clock.now()
        order.cancel(now)
        customer = self._require_customer(order.customer_id)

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
            self.products.release_stock(item.product_id, item.quantity)
            self._record(Aggregate.PRODUCT, item.product_id)

        payment = order.payment
        if payment is not None and payment.status == PaymentStatus.SUCCESS:
            self.gateway.refund(
                provider_reference=payment.provider_reference,
                amount_cents=payment.amount.cents,
            )
            payment.mark_refunded(now)
            self.payments.save(payment)

        notification = order_cancelled_email(
            customer_id=customer.id,
            customer_name=customer.name,
            recipient=customer.email.value,
            order_id=order_id,
            amount_cents=order.total.cents,
            now=now,
        )
        self.notifications.add(notification)
        assert notification.id is not None

        self._record(Aggregate.ORDER, order_id)
        self._record(Aggregate.NOTIFICATION, notification.id)
        return self._order_view(order)

    def update_order_status(self, order_id: int, status: OrderStatus) -> OrderView:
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
        self._record(Aggregate.ORDER, order_id)
        return self._order_view(order)

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def take_events(self) -> list[ProjectionEvent]:
        events, self._events = self._events, []
        return events

    def _record(self, aggregate: Aggregate, key: int) -> None:
        self._events.append(ProjectionEvent(aggregate=aggregate, key=key))

    # ------------------------------------------------------------------
    # Lookups and validation
    # ------------------------------------------------------------------

    def _require_customer(self, customer_id: int) -> Customer:
        customer = self.customers.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return customer

    def _require_product(self, product_id: int) -> Product:
        product = self.products.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        return product

    def _require_cart(self, customer_id: int) -> Cart:
        cart = self.carts.get_by_customer(customer_id)
        if cart is None:
            # Defensive: every customer created by a command has a cart. A row
            # inserted directly into the write database might not.
            cart = self.carts.create_for_customer(customer_id)
        return cart

    def _checkout_lines(self, cart: Cart) -> list[OrderLineInput]:
        lines: list[OrderLineInput] = []
        for item in cart.items:
            product = self.products.get(item.product_id)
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
                    unit_price_cents=product.price.cents,
                    quantity=item.quantity,
                )
            )
        return lines

    @staticmethod
    def _ensure_available(product: Product, requested: int) -> None:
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

    # ------------------------------------------------------------------
    # DTO builders
    # ------------------------------------------------------------------

    @staticmethod
    def _customer_view(customer: Customer) -> CustomerView:
        assert customer.id is not None
        return CustomerView(
            id=customer.id,
            name=customer.name,
            email=customer.email.value,
            phone=customer.phone,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
        )

    @staticmethod
    def _product_view(product: Product) -> ProductView:
        assert product.id is not None
        return ProductView(
            id=product.id,
            name=product.name,
            description=product.description,
            price_cents=product.price.cents,
            stock_quantity=product.stock_quantity,
            is_active=product.is_active,
            created_at=product.created_at,
            updated_at=product.updated_at,
        )

    def _cart_view(self, cart: Cart) -> CartView:
        if cart.id is None or cart.created_at is None or cart.updated_at is None:
            raise ValueError("Cannot snapshot an unsaved cart")

        items: list[CartItemView] = []
        total_cents = 0
        for item in cart.items:
            product = self.products.get(item.product_id)
            if product is None:
                name = "(unavailable product)"
                unit_price_cents = 0
            else:
                name = product.name
                unit_price_cents = product.price.cents
            line_total_cents = unit_price_cents * item.quantity
            total_cents += line_total_cents
            items.append(
                CartItemView(
                    product_id=item.product_id,
                    product_name=name,
                    quantity=item.quantity,
                    unit_price_cents=unit_price_cents,
                    line_total_cents=line_total_cents,
                )
            )

        return CartView(
            id=cart.id,
            customer_id=cart.customer_id,
            items=items,
            total_cents=total_cents,
            created_at=cart.created_at,
            updated_at=cart.updated_at,
        )

    @staticmethod
    def _order_view(order: Order) -> OrderView:
        if order.id is None or order.created_at is None or order.updated_at is None:
            raise ValueError("Cannot snapshot an unsaved order")

        payment = order.payment
        payment_view = (
            PaymentView(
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

        return OrderView(
            id=order.id,
            customer_id=order.customer_id,
            status=order.status,
            total_cents=order.total.cents,
            items=[
                OrderItemView(
                    product_id=item.product_id,
                    product_name=item.product_name,
                    quantity=item.quantity,
                    unit_price_cents=item.unit_price.cents,
                    line_total_cents=item.line_total.cents,
                )
                for item in order.items
            ],
            payment=payment_view,
            created_at=order.created_at,
            updated_at=order.updated_at,
            cancelled_at=order.cancelled_at,
        )
