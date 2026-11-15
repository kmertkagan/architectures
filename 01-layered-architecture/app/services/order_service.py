"""Checkout, order history, cancellation and fulfilment status use cases."""

import logging

from sqlalchemy.orm import Session

from app.models.base import utc_now
from app.models.enums import OrderStatus, PaymentStatus
from app.models.order import Order, OrderItem
from app.models.payment import Payment
from app.models.product import Product
from app.repositories.cart_repository import CartRepository
from app.repositories.customer_repository import CustomerRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.payment_repository import PaymentRepository
from app.repositories.product_repository import ProductRepository
from app.schemas.order import OrderCreate, OrderStatusUpdate
from app.services.exceptions import ConflictError, NotFoundError, PaymentDeclinedError
from app.services.notification_service import NotificationService
from app.services.order_rules import ALLOWED_STATUS_TRANSITIONS, can_transition
from app.services.payment_gateway import SimulatedPaymentGateway

logger = logging.getLogger(__name__)


class OrderService:
    def __init__(
        self,
        db: Session,
        customers: CustomerRepository,
        products: ProductRepository,
        carts: CartRepository,
        orders: OrderRepository,
        payments: PaymentRepository,
        notifications: NotificationService,
        gateway: SimulatedPaymentGateway,
    ) -> None:
        self.db = db
        self.customers = customers
        self.products = products
        self.carts = carts
        self.orders = orders
        self.payments = payments
        self.notifications = notifications
        self.gateway = gateway

    def create(self, customer_id: int, payload: OrderCreate) -> Order:
        customer = self.customers.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)

        cart = self.carts.get_by_customer(customer_id)
        if cart is None or not cart.items:
            raise ConflictError(
                "Cart is empty", details={"reason": "empty_cart", "customer_id": customer_id}
            )

        # Snapshot the products before writing anything: if a price or stock
        # level changes concurrently, the snapshot shows what was validated.
        lines: list[tuple[Product, int]] = []
        for item in cart.items:
            product = item.product
            if not product.is_active:
                raise ConflictError(
                    "A product in the cart is no longer available",
                    details={"reason": "product_unavailable", "product_id": product.id},
                )
            if item.quantity > product.stock_quantity:
                raise ConflictError(
                    f"Only {product.stock_quantity} unit(s) of '{product.name}' are available",
                    details={
                        "reason": "insufficient_stock",
                        "product_id": product.id,
                        "requested": item.quantity,
                        "available": product.stock_quantity,
                    },
                )
            lines.append((product, item.quantity))

        total_cents = sum(product.price_cents * quantity for product, quantity in lines)

        try:
            order = Order(
                customer_id=customer.id,
                status=OrderStatus.PENDING,
                total_cents=total_cents,
                items=[
                    OrderItem(
                        product_id=product.id,
                        product_name=product.name,
                        unit_price_cents=product.price_cents,
                        quantity=quantity,
                        line_total_cents=product.price_cents * quantity,
                    )
                    for product, quantity in lines
                ],
            )
            self.orders.add(order)
            self.db.flush()  # assign order.id before payment/items reference it

            # Reserve stock with conditional UPDATEs. If any item loses the
            # race, the exception rolls the whole use case back.
            for product, quantity in lines:
                if not self.products.try_decrement_stock(product.id, quantity):
                    raise ConflictError(
                        f"Not enough stock for '{product.name}' anymore",
                        details={
                            "reason": "insufficient_stock",
                            "product_id": product.id,
                            "requested": quantity,
                        },
                    )

            payment = Payment(
                order_id=order.id,
                amount_cents=total_cents,
                status=PaymentStatus.PENDING,
                provider=self.gateway.provider_name,
            )
            self.payments.add(payment)
            self.db.flush()

            # In a real system this network call must not run inside a DB
            # transaction. It is simulated here, and the risk is documented:
            # a crash after charging but before COMMIT loses the order while
            # the customer has paid. Outbox/Saga phases address this.
            result = self.gateway.charge(
                amount_cents=total_cents,
                card_number=payload.payment.card_number,
                card_holder=payload.payment.card_holder,
                order_reference=f"ORDER-{order.id}",
            )

            if not result.success:
                reason = result.failure_reason or "declined"
                payment.status = PaymentStatus.FAILED
                payment.failure_reason = reason
                order.status = OrderStatus.PAYMENT_FAILED
                for product, quantity in lines:
                    self.products.increment_stock(product.id, quantity)

                # Commit the failure record, then raise. The cart is kept so
                # the customer can retry with another card.
                self.db.commit()
                raise PaymentDeclinedError(order_id=order.id, reason=reason)

            payment.status = PaymentStatus.SUCCESS
            payment.provider_reference = result.reference
            order.status = OrderStatus.CONFIRMED
            self.carts.clear(cart)
            self.notifications.notify_order_created(customer=customer, order=order)
            self.db.commit()
        except PaymentDeclinedError:
            raise
        except Exception:
            self.db.rollback()
            raise

        logger.info("Order %s confirmed for customer %s", order.id, customer.id)
        return self._reload(order.id)

    def get(self, order_id: int) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)
        return order

    def list_for_customer(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> tuple[list[Order], int]:
        if self.customers.get(customer_id) is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return self.orders.list_by_customer(
            customer_id, limit=limit, offset=offset, status=status
        )

    def cancel(self, order_id: int) -> Order:
        order = self.get(order_id)

        if order.status == OrderStatus.CANCELLED:
            raise ConflictError(
                "Order is already cancelled",
                details={"reason": "already_cancelled", "order_id": order_id},
            )
        if order.status != OrderStatus.CONFIRMED:
            raise ConflictError(
                f"Order in status {order.status.value} cannot be cancelled",
                details={
                    "reason": "invalid_transition",
                    "current_status": order.status.value,
                    "allowed_statuses": [OrderStatus.CONFIRMED.value],
                },
            )

        customer = self.customers.get(order.customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", order.customer_id)

        try:
            # Compare-and-set prevents two concurrent cancellations from both
            # restoring stock: only one request can move CONFIRMED -> CANCELLED.
            transitioned = self.orders.try_transition(
                order_id,
                expected=OrderStatus.CONFIRMED,
                target=OrderStatus.CANCELLED,
                cancelled_at=utc_now(),
            )
            if not transitioned:
                raise ConflictError(
                    "Order status changed concurrently; retry the request",
                    details={"reason": "concurrent_update", "order_id": order_id},
                )

            for item in order.items:
                self.products.increment_stock(item.product_id, item.quantity)

            payment = order.payment
            if payment is not None and payment.status == PaymentStatus.SUCCESS:
                self.gateway.refund(
                    provider_reference=payment.provider_reference,
                    amount_cents=payment.amount_cents,
                )
                payment.status = PaymentStatus.REFUNDED

            self.notifications.notify_order_cancelled(customer=customer, order=order)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        logger.info("Order %s cancelled for customer %s", order_id, customer.id)
        return self._reload(order_id)

    def update_status(self, order_id: int, payload: OrderStatusUpdate) -> Order:
        order = self.get(order_id)

        if not can_transition(order.status, payload.status):
            allowed = sorted(
                status.value for status in ALLOWED_STATUS_TRANSITIONS.get(order.status, ())
            )
            raise ConflictError(
                f"Cannot change order status from {order.status.value} to {payload.status.value}",
                details={
                    "reason": "invalid_transition",
                    "current_status": order.status.value,
                    "target_status": payload.status.value,
                    "allowed_statuses": allowed,
                },
            )

        try:
            transitioned = self.orders.try_transition(
                order_id, expected=order.status, target=payload.status
            )
            if not transitioned:
                raise ConflictError(
                    "Order status changed concurrently; retry the request",
                    details={"reason": "concurrent_update", "order_id": order_id},
                )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        return self._reload(order_id)

    def _reload(self, order_id: int) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)
        return order
