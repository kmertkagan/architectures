"""Write-side repositories: load, map, write and flush.

Repositories never commit. The command scope owns the transaction boundary.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.contracts import OrderStatus
from app.shared.database import utc_now
from app.shared.money import Email, Money
from app.write.domain import Cart, CartItem, Customer, Notification, Order, OrderItem, Payment, Product
from app.write.models import (
    CartItemModel,
    CartModel,
    CustomerModel,
    NotificationModel,
    OrderItemModel,
    OrderModel,
    PaymentModel,
    ProductModel,
)


# ---------------------------------------------------------------------------
# Row -> entity
# ---------------------------------------------------------------------------


def to_customer(row: CustomerModel) -> Customer:
    return Customer(
        id=row.id,
        name=row.name,
        email=Email(row.email),
        phone=row.phone,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def to_product(row: ProductModel) -> Product:
    return Product(
        id=row.id,
        name=row.name,
        description=row.description,
        price=Money.from_cents(row.price_cents),
        stock_quantity=row.stock_quantity,
        is_active=row.is_active,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def to_cart(row: CartModel) -> Cart:
    return Cart(
        id=row.id,
        customer_id=row.customer_id,
        items=[
            CartItem(product_id=item.product_id, quantity=item.quantity)
            for item in row.items
        ],
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def to_payment(row: PaymentModel) -> Payment:
    return Payment(
        id=row.id,
        order_id=row.order_id,
        amount=Money.from_cents(row.amount_cents),
        status=row.status,
        provider=row.provider,
        provider_reference=row.provider_reference,
        failure_reason=row.failure_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def to_order(row: OrderModel) -> Order:
    return Order(
        id=row.id,
        customer_id=row.customer_id,
        status=row.status,
        total=Money.from_cents(row.total_cents),
        items=[
            OrderItem(
                product_id=item.product_id,
                product_name=item.product_name,
                unit_price=Money.from_cents(item.unit_price_cents),
                quantity=item.quantity,
                line_total=Money.from_cents(item.line_total_cents),
            )
            for item in row.items
        ],
        payment=to_payment(row.payment) if row.payment is not None else None,
        created_at=row.created_at,
        updated_at=row.updated_at,
        cancelled_at=row.cancelled_at,
    )


def to_notification(row: NotificationModel) -> Notification:
    return Notification(
        id=row.id,
        customer_id=row.customer_id,
        order_id=row.order_id,
        type=row.type,
        channel=row.channel,
        recipient=row.recipient,
        subject=row.subject,
        body=row.body,
        status=row.status,
        created_at=row.created_at,
    )


# ---------------------------------------------------------------------------
# Repositories
# ---------------------------------------------------------------------------


class CustomerRepository:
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
        self.session.flush()
        customer.id = row.id

    def save(self, customer: Customer) -> None:
        row = self.session.get(CustomerModel, customer.id)
        if row is None:  # pragma: no cover - callers only save loaded entities
            raise LookupError(f"Customer {customer.id} is not persisted")
        row.name = customer.name
        row.email = customer.email.value
        row.phone = customer.phone
        row.updated_at = customer.updated_at
        self.session.flush()


class ProductRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, product_id: int) -> Product | None:
        row = self.session.get(ProductModel, product_id)
        return to_product(row) if row is not None else None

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
        row.name = product.name
        row.description = product.description
        row.price_cents = product.price.cents
        row.stock_quantity = product.stock_quantity
        row.is_active = product.is_active
        row.updated_at = product.updated_at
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


class CartRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_customer(self, customer_id: int) -> Cart | None:
        statement = (
            select(CartModel)
            .options(selectinload(CartModel.items))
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


class OrderRepository:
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
        row = self.session.scalar(
            self._with_relations().where(OrderModel.id == order_id)
        )
        return to_order(row) if row is not None else None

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
        row.status = order.status
        row.cancelled_at = order.cancelled_at
        row.updated_at = order.updated_at or utc_now()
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


class PaymentRepository:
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
        row.status = payment.status
        row.provider = payment.provider
        row.provider_reference = payment.provider_reference
        row.failure_reason = payment.failure_reason
        row.updated_at = payment.updated_at
        self.session.flush()


class NotificationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, notification: Notification) -> None:
        row = NotificationModel(
            customer_id=notification.customer_id,
            order_id=notification.order_id,
            type=notification.type,
            channel=notification.channel,
            recipient=notification.recipient,
            subject=notification.subject,
            body=notification.body,
            status=notification.status,
            created_at=notification.created_at,
        )
        self.session.add(row)
        self.session.flush()
        notification.id = row.id
