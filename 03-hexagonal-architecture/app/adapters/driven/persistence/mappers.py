"""Persistence mappings between SQLAlchemy rows and domain entities."""

from __future__ import annotations

from app.core.domain.entities.cart import Cart, CartItem
from app.core.domain.entities.customer import Customer
from app.core.domain.entities.notification import Notification
from app.core.domain.entities.order import Order, OrderItem
from app.core.domain.entities.payment import Payment
from app.core.domain.entities.product import Product
from app.core.domain.value_objects import Email, Money
from app.adapters.driven.persistence.models import (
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
# Row -> domain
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


def to_cart_item(row: CartItemModel) -> CartItem:
    return CartItem(product=to_product(row.product), quantity=row.quantity)


def to_cart(row: CartModel) -> Cart:
    return Cart(
        id=row.id,
        customer_id=row.customer_id,
        items=[to_cart_item(item) for item in row.items],
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def to_order_item(row: OrderItemModel) -> OrderItem:
    return OrderItem(
        product_id=row.product_id,
        product_name=row.product_name,
        unit_price=Money.from_cents(row.unit_price_cents),
        quantity=row.quantity,
        line_total=Money.from_cents(row.line_total_cents),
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
        items=[to_order_item(item) for item in row.items],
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
        recipient=Email(row.recipient),
        subject=row.subject,
        body=row.body,
        status=row.status,
        created_at=row.created_at,
    )


# ---------------------------------------------------------------------------
# Domain -> row
# ---------------------------------------------------------------------------


def apply_customer(entity: Customer, row: CustomerModel) -> None:
    row.name = entity.name
    row.email = entity.email.value
    row.phone = entity.phone
    row.updated_at = entity.updated_at


def apply_product(entity: Product, row: ProductModel) -> None:
    row.name = entity.name
    row.description = entity.description
    row.price_cents = entity.price.cents
    row.stock_quantity = entity.stock_quantity
    row.is_active = entity.is_active
    row.updated_at = entity.updated_at


def apply_order(entity: Order, row: OrderModel) -> None:
    row.status = entity.status
    row.cancelled_at = entity.cancelled_at
    row.updated_at = entity.updated_at


def apply_payment(entity: Payment, row: PaymentModel) -> None:
    row.status = entity.status
    row.provider = entity.provider
    row.provider_reference = entity.provider_reference
    row.failure_reason = entity.failure_reason
    row.updated_at = entity.updated_at
