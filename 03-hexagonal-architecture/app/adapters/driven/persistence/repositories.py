"""SQLAlchemy repository adapters.

Each class implements a port from app.core.ports.driven. Business rules stay
out of this module: repositories load, map, write and flush, nothing more.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.application.common import PageResult
from app.core.domain.entities.cart import Cart
from app.core.domain.entities.customer import Customer
from app.core.domain.entities.notification import Notification
from app.core.domain.entities.order import Order
from app.core.domain.entities.payment import Payment
from app.core.domain.entities.product import Product
from app.core.domain.enums import OrderStatus
from app.core.domain.value_objects import Email
from app.adapters.driven.persistence.mappers import (
    apply_customer,
    apply_order,
    apply_payment,
    apply_product,
    to_cart,
    to_customer,
    to_notification,
    to_order,
    to_product,
)
from app.adapters.driven.persistence.models import (
    CartItemModel,
    CartModel,
    CustomerModel,
    NotificationModel,
    OrderItemModel,
    OrderModel,
    PaymentModel,
    ProductModel,
    utc_now,
)


class SqlAlchemyCustomerRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, customer_id: int) -> Customer | None:
        row = self.session.get(CustomerModel, customer_id)
        return to_customer(row) if row is not None else None

    def get_by_email(self, email: Email) -> Customer | None:
        row = self.session.scalar(
            select(CustomerModel).where(CustomerModel.email == email.value)
        )
        return to_customer(row) if row is not None else None

    def add(self, customer: Customer) -> None:
        row = CustomerModel(
            name=customer.name,
            email=customer.email.value,
            phone=customer.phone,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
        )
        self.session.add(row)
        self.session.flush()  # assign the identity before the cart references it
        customer.id = row.id

    def save(self, customer: Customer) -> None:
        row = self._require(customer.id)
        apply_customer(customer, row)
        self.session.flush()

    def _require(self, customer_id: int | None) -> CustomerModel:
        row = self.session.get(CustomerModel, customer_id)
        if row is None:  # pragma: no cover - callers only save loaded entities
            raise LookupError(f"Customer {customer_id} is not persisted")
        return row


class SqlAlchemyProductRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, product_id: int) -> Product | None:
        row = self.session.get(ProductModel, product_id)
        return to_product(row) if row is not None else None

    def list(
        self,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> PageResult[Product]:
        filters = []
        if search:
            filters.append(ProductModel.name.ilike(f"%{search}%"))
        if is_active is not None:
            filters.append(ProductModel.is_active.is_(is_active))

        base = select(ProductModel).where(*filters)
        total = self.session.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        rows = list(
            self.session.scalars(
                base.order_by(ProductModel.id).limit(limit).offset(offset)
            )
        )
        return PageResult(items=[to_product(row) for row in rows], total=int(total))

    def add(self, product: Product) -> None:
        row = ProductModel(
            name=product.name,
            description=product.description,
            price_cents=product.price.cents,
            stock_quantity=product.stock_quantity,
            is_active=product.is_active,
            created_at=product.created_at,
            updated_at=product.updated_at,
        )
        self.session.add(row)
        self.session.flush()
        product.id = row.id

    def save(self, product: Product) -> None:
        row = self.session.get(ProductModel, product.id)
        if row is None:  # pragma: no cover - callers only save loaded entities
            raise LookupError(f"Product {product.id} is not persisted")
        apply_product(product, row)
        self.session.flush()

    def reserve_stock(self, product_id: int, quantity: int) -> bool:
        """Atomically reserve stock.

        A plain "read stock, then subtract" is a race: two checkouts can read
        the same value and both succeed. The WHERE clause makes the database
        the arbiter. rowcount == 0 means somebody else took the stock first.
        """
        statement = (
            update(ProductModel)
            .where(
                ProductModel.id == product_id,
                ProductModel.is_active.is_(True),
                ProductModel.stock_quantity >= quantity,
            )
            .values(stock_quantity=ProductModel.stock_quantity - quantity)
            .execution_options(synchronize_session="fetch")
        )
        result = self.session.execute(statement)
        return result.rowcount == 1

    def release_stock(self, product_id: int, quantity: int) -> None:
        """Return stock after a failed payment or a cancellation."""
        statement = (
            update(ProductModel)
            .where(ProductModel.id == product_id)
            .values(stock_quantity=ProductModel.stock_quantity + quantity)
            .execution_options(synchronize_session="fetch")
        )
        self.session.execute(statement)


class SqlAlchemyCartRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_customer(self, customer_id: int) -> Cart | None:
        # selectinload avoids the N+1 queries that lazy loading would cause
        # when mapping every item's product.
        statement = (
            select(CartModel)
            .options(selectinload(CartModel.items).selectinload(CartItemModel.product))
            .where(CartModel.customer_id == customer_id)
            .execution_options(populate_existing=True)
        )
        row = self.session.scalar(statement)
        return to_cart(row) if row is not None else None

    def create_for_customer(self, customer_id: int) -> Cart:
        row = CartModel(customer_id=customer_id)
        self.session.add(row)
        self.session.flush()
        return to_cart(row)

    def save(self, cart: Cart) -> None:
        row = self._row_with_items(cart.id)
        existing = {item.product_id: item for item in row.items}
        wanted = {item.product_id: item for item in cart.items}

        for product_id, row_item in list(existing.items()):
            if product_id not in wanted:
                row.items.remove(row_item)

        for product_id, entity_item in wanted.items():
            if product_id in existing:
                existing[product_id].quantity = entity_item.quantity
            else:
                row.items.append(
                    CartItemModel(
                        product_id=product_id, quantity=entity_item.quantity
                    )
                )

        row.updated_at = cart.updated_at or utc_now()
        self.session.flush()

    def _row_with_items(self, cart_id: int | None) -> CartModel:
        row = self.session.scalar(
            select(CartModel)
            .options(selectinload(CartModel.items))
            .where(CartModel.id == cart_id)
            .execution_options(populate_existing=True)
        )
        if row is None:  # pragma: no cover - callers only save loaded carts
            raise LookupError(f"Cart {cart_id} is not persisted")
        return row


class SqlAlchemyOrderRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, order: Order) -> None:
        row = OrderModel(
            customer_id=order.customer_id,
            status=order.status,
            total_cents=order.total.cents,
            cancelled_at=order.cancelled_at,
            created_at=order.created_at or utc_now(),
            updated_at=order.updated_at or utc_now(),
            items=[
                OrderItemModel(
                    product_id=item.product_id,
                    product_name=item.product_name,
                    unit_price_cents=item.unit_price.cents,
                    quantity=item.quantity,
                    line_total_cents=item.line_total.cents,
                )
                for item in order.items
            ],
        )
        self.session.add(row)
        self.session.flush()
        order.id = row.id

    def get(self, order_id: int) -> Order | None:
        row = self.session.scalar(self._with_relations().where(OrderModel.id == order_id))
        return to_order(row) if row is not None else None

    def list_by_customer(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> PageResult[Order]:
        filters = [OrderModel.customer_id == customer_id]
        if status is not None:
            filters.append(OrderModel.status == status)

        base = select(OrderModel).where(*filters)
        total = self.session.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        rows = list(
            self.session.scalars(
                base.options(
                    selectinload(OrderModel.items),
                    selectinload(OrderModel.payment),
                )
                .order_by(OrderModel.created_at.desc(), OrderModel.id.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return PageResult(items=[to_order(row) for row in rows], total=int(total))

    def try_transition(
        self,
        order_id: int,
        *,
        expected: OrderStatus,
        target: OrderStatus,
        cancelled_at: datetime | None = None,
    ) -> bool:
        values: dict[str, object] = {"status": target}
        if cancelled_at is not None:
            values["cancelled_at"] = cancelled_at

        statement = (
            update(OrderModel)
            .where(OrderModel.id == order_id, OrderModel.status == expected)
            .values(**values)
            .execution_options(synchronize_session="fetch")
        )
        result = self.session.execute(statement)
        return result.rowcount == 1

    def save(self, order: Order) -> None:
        row = self.session.get(OrderModel, order.id)
        if row is None:  # pragma: no cover - callers only save loaded entities
            raise LookupError(f"Order {order.id} is not persisted")
        apply_order(order, row)
        self.session.flush()

    @staticmethod
    def _with_relations():
        return (
            select(OrderModel)
            .options(
                selectinload(OrderModel.items),
                selectinload(OrderModel.payment),
            )
            .execution_options(populate_existing=True)
        )


class SqlAlchemyPaymentRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, payment: Payment) -> None:
        row = PaymentModel(
            order_id=payment.order_id,
            amount_cents=payment.amount.cents,
            status=payment.status,
            provider=payment.provider,
            provider_reference=payment.provider_reference,
            failure_reason=payment.failure_reason,
            created_at=payment.created_at,
            updated_at=payment.updated_at,
        )
        self.session.add(row)
        self.session.flush()
        payment.id = row.id

    def save(self, payment: Payment) -> None:
        row = self.session.get(PaymentModel, payment.id)
        if row is None:  # pragma: no cover - callers only save loaded payments
            raise LookupError(f"Payment {payment.id} is not persisted")
        apply_payment(payment, row)
        self.session.flush()


class SqlAlchemyNotificationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, notification: Notification) -> None:
        row = NotificationModel(
            customer_id=notification.customer_id,
            order_id=notification.order_id,
            type=notification.type,
            channel=notification.channel,
            recipient=notification.recipient.value,
            subject=notification.subject,
            body=notification.body,
            status=notification.status,
            created_at=notification.created_at,
        )
        self.session.add(row)
        self.session.flush()
        notification.id = row.id

    def list_by_customer(
        self, customer_id: int, *, limit: int, offset: int
    ) -> PageResult[Notification]:
        base = select(NotificationModel).where(
            NotificationModel.customer_id == customer_id
        )
        total = self.session.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        rows = list(
            self.session.scalars(
                base.order_by(
                    NotificationModel.created_at.desc(), NotificationModel.id.desc()
                )
                .limit(limit)
                .offset(offset)
            )
        )
        return PageResult(
            items=[to_notification(row) for row in rows], total=int(total)
        )
