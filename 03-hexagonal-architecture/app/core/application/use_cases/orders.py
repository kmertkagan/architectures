"""Order use cases: checkout, history, cancellation and fulfilment status."""

from __future__ import annotations

import logging

from app.core.application.commands import (
    CancelOrder,
    Checkout,
    ListOrders,
    UpdateOrderStatus,
)
from app.core.application.common import PageResult
from app.core.application.exceptions import (
    ConflictError,
    NotFoundError,
    PaymentDeclinedError,
)
from app.core.ports.driven import (
    Clock,
    NotificationSender,
    PaymentGateway,
    UnitOfWork,
)
from app.core.application.use_cases.base import UseCase
from app.core.domain.entities.customer import Customer
from app.core.domain.entities.order import Order
from app.core.domain.entities.payment import Payment
from app.core.domain.enums import OrderStatus, PaymentStatus

logger = logging.getLogger(__name__)


class GetOrderUseCase(UseCase):
    def execute(self, order_id: int) -> Order:
        order = self.uow.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)
        return order


class ListOrdersUseCase(UseCase):
    def execute(self, command: ListOrders) -> PageResult[Order]:
        if self.uow.customers.get(command.customer_id) is None:
            raise NotFoundError.for_resource("customer", command.customer_id)
        return self.uow.orders.list_by_customer(
            command.customer_id,
            limit=command.limit,
            offset=command.offset,
            status=command.status,
        )


class CheckoutOrderUseCase(UseCase):
    """The orchestration that Phase 1 spread across services and repositories."""

    def __init__(
        self,
        uow: UnitOfWork,
        clock: Clock,
        gateway: PaymentGateway,
        notifications: NotificationSender,
    ) -> None:
        super().__init__(uow, clock)
        self.gateway = gateway
        self.notifications = notifications

    def execute(self, command: Checkout) -> Order:
        customer = self._customer(command.customer_id)
        cart = self.uow.carts.get_by_customer(command.customer_id)
        if cart is None or not cart.items:
            raise ConflictError(
                "Cart is empty",
                details={
                    "reason": "empty_cart",
                    "customer_id": command.customer_id,
                },
            )

        # Snapshot the products before writing anything: if a price or stock
        # level changes concurrently, the snapshot shows what was validated.
        lines = []
        for item in cart.items:
            product = item.product
            if not product.is_active:
                raise ConflictError(
                    "A product in the cart is no longer available",
                    details={
                        "reason": "product_unavailable",
                        "product_id": product.id,
                    },
                )
            if item.quantity > product.stock_quantity:
                raise ConflictError(
                    f"Only {product.stock_quantity} unit(s) of "
                    f"'{product.name}' are available",
                    details={
                        "reason": "insufficient_stock",
                        "product_id": product.id,
                        "requested": item.quantity,
                        "available": product.stock_quantity,
                    },
                )
            lines.append((product, item.quantity))

        now = self.clock.now()
        order = Order.create(
            customer_id=customer.id or command.customer_id,
            lines=lines,
            now=now,
        )

        try:
            self.uow.orders.add(order)
            assert order.id is not None

            # Reserve stock with conditional UPDATEs. If any item loses the
            # race, the exception rolls the whole use case back.
            for product, quantity in lines:
                if not self.uow.products.reserve_stock(product.id or 0, quantity):
                    raise ConflictError(
                        f"Not enough stock for '{product.name}' anymore",
                        details={
                            "reason": "insufficient_stock",
                            "product_id": product.id,
                            "requested": quantity,
                        },
                    )

            payment = Payment.create_pending(
                order_id=order.id,
                amount=order.total,
                provider=self.gateway.provider_name,
                now=now,
            )
            self.uow.payments.add(payment)
            order.attach_payment(payment)

            # In a real system this network call must not run inside a DB
            # transaction. It is simulated here, and the risk is documented:
            # a crash after charging but before COMMIT loses the order while
            # the customer has paid. Outbox/Saga phases address this.
            result = self.gateway.charge(
                amount_cents=order.total.cents,
                card_number=command.card_number,
                card_holder=command.card_holder,
                order_reference=f"ORDER-{order.id}",
            )

            if not result.success:
                reason = result.failure_reason or "declined"
                payment.mark_failed(reason, now)
                order.mark_payment_failed(now)
                for product, quantity in lines:
                    self.uow.products.release_stock(product.id or 0, quantity)

                self.uow.orders.save(order)
                self.uow.payments.save(payment)

                # Commit the failure record, then raise. The cart is kept so
                # the customer can retry with another card.
                self.uow.commit()
                raise PaymentDeclinedError(order_id=order.id, reason=reason)

            payment.mark_succeeded(result.reference or "", now)
            order.mark_confirmed(now)
            self.uow.orders.save(order)
            self.uow.payments.save(payment)

            cart.clear(now)
            self.uow.carts.save(cart)
            self.uow.notifications.add(
                self.notifications.send_order_created(customer=customer, order=order)
            )
            self.uow.commit()
        except PaymentDeclinedError:
            raise
        except Exception:
            self.uow.rollback()
            raise

        logger.info("Order %s confirmed for customer %s", order.id, customer.id)
        return self._reload(order.id)

    def _customer(self, customer_id: int) -> Customer:
        customer = self.uow.customers.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return customer

    def _reload(self, order_id: int) -> Order:
        order = self.uow.orders.get(order_id)
        if order is None:  # pragma: no cover - defensive
            raise NotFoundError.for_resource("order", order_id)
        return order


class CancelOrderUseCase(UseCase):
    def __init__(
        self,
        uow: UnitOfWork,
        clock: Clock,
        gateway: PaymentGateway,
        notifications: NotificationSender,
    ) -> None:
        super().__init__(uow, clock)
        self.gateway = gateway
        self.notifications = notifications

    def execute(self, command: CancelOrder) -> Order:
        order = self.uow.orders.get(command.order_id)
        if order is None:
            raise NotFoundError.for_resource("order", command.order_id)

        now = self.clock.now()
        order.cancel(now)

        customer = self.uow.customers.get(order.customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", order.customer_id)

        try:
            # Compare-and-set prevents two concurrent cancellations from both
            # restoring stock: only one request can move CONFIRMED -> CANCELLED.
            transitioned = self.uow.orders.try_transition(
                command.order_id,
                expected=OrderStatus.CONFIRMED,
                target=OrderStatus.CANCELLED,
                cancelled_at=now,
            )
            if not transitioned:
                raise ConflictError(
                    "Order status changed concurrently; retry the request",
                    details={
                        "reason": "concurrent_update",
                        "order_id": command.order_id,
                    },
                )

            for item in order.items:
                self.uow.products.release_stock(
                    item.product_id, item.quantity
                )

            payment = order.payment
            if payment is not None and payment.status == PaymentStatus.SUCCESS:
                self.gateway.refund(
                    provider_reference=payment.provider_reference,
                    amount_cents=payment.amount.cents,
                )
                payment.mark_refunded(now)
                self.uow.payments.save(payment)

            self.uow.notifications.add(
                self.notifications.send_order_cancelled(
                    customer=customer, order=order
                )
            )
            self.uow.commit()
        except Exception:
            self.uow.rollback()
            raise

        logger.info("Order %s cancelled for customer %s", command.order_id, customer.id)
        return self._reload(command.order_id)

    def _reload(self, order_id: int) -> Order:
        order = self.uow.orders.get(order_id)
        if order is None:  # pragma: no cover - defensive
            raise NotFoundError.for_resource("order", order_id)
        return order


class UpdateOrderStatusUseCase(UseCase):
    def execute(self, command: UpdateOrderStatus) -> Order:
        order = self.uow.orders.get(command.order_id)
        if order is None:
            raise NotFoundError.for_resource("order", command.order_id)

        expected = order.status
        order.transition_to(command.status, self.clock.now())

        try:
            transitioned = self.uow.orders.try_transition(
                command.order_id, expected=expected, target=command.status
            )
            if not transitioned:
                raise ConflictError(
                    "Order status changed concurrently; retry the request",
                    details={
                        "reason": "concurrent_update",
                        "order_id": command.order_id,
                    },
                )
            self.uow.commit()
        except Exception:
            self.uow.rollback()
            raise

        return self._reload(command.order_id)

    def _reload(self, order_id: int) -> Order:
        order = self.uow.orders.get(order_id)
        if order is None:  # pragma: no cover - defensive
            raise NotFoundError.for_resource("order", order_id)
        return order
