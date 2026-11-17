"""Write-side persistence models.

Every table is prefixed with ``write_`` and lives on ``WriteBase``. The schema
is normalized because commands need invariants, atomic updates and a single
source of truth. Reads never use these tables.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.contracts import (
    NotificationStatus,
    NotificationType,
    OrderStatus,
    PaymentStatus,
)
from app.shared.database import TimestampMixin, UTCDateTime
from app.write.database import WriteBase


class CustomerModel(TimestampMixin, WriteBase):
    __tablename__ = "write_customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Stored lowercase by the domain Email value object so the unique
    # constraint is case-insensitive in practice.
    email: Mapped[str] = mapped_column(
        String(320), unique=True, index=True, nullable=False
    )
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)


class ProductModel(TimestampMixin, WriteBase):
    __tablename__ = "write_products"
    __table_args__ = (
        CheckConstraint("price_cents > 0", name="ck_write_products_price_positive"),
        CheckConstraint(
            "stock_quantity >= 0", name="ck_write_products_stock_non_negative"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    stock_quantity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)


class CartModel(TimestampMixin, WriteBase):
    __tablename__ = "write_carts"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("write_customers.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    items: Mapped[list["CartItemModel"]] = relationship(
        back_populates="cart", cascade="all, delete-orphan", order_by="CartItemModel.id"
    )


class CartItemModel(TimestampMixin, WriteBase):
    __tablename__ = "write_cart_items"
    __table_args__ = (
        UniqueConstraint("cart_id", "product_id", name="uq_write_cart_items"),
        CheckConstraint("quantity > 0", name="ck_write_cart_items_quantity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cart_id: Mapped[int] = mapped_column(
        ForeignKey("write_carts.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("write_products.id", ondelete="CASCADE"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    cart: Mapped[CartModel] = relationship(back_populates="items")


class OrderModel(TimestampMixin, WriteBase):
    __tablename__ = "write_orders"
    __table_args__ = (
        CheckConstraint("total_cents >= 0", name="ck_write_orders_total"),
        Index("ix_write_orders_customer_created", "customer_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("write_customers.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[OrderStatus] = mapped_column(
        SAEnum(OrderStatus, native_enum=False, length=32, validate_strings=True),
        default=OrderStatus.PENDING,
        nullable=False,
    )
    total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    items: Mapped[list["OrderItemModel"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderItemModel.id"
    )
    payment: Mapped["PaymentModel | None"] = relationship(
        back_populates="order", uselist=False
    )


class OrderItemModel(TimestampMixin, WriteBase):
    __tablename__ = "write_order_items"
    __table_args__ = (
        CheckConstraint("unit_price_cents > 0", name="ck_write_order_items_price"),
        CheckConstraint("quantity > 0", name="ck_write_order_items_quantity"),
        CheckConstraint("line_total_cents > 0", name="ck_write_order_items_total"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("write_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(nullable=False)
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    order: Mapped[OrderModel] = relationship(back_populates="items")


class PaymentModel(TimestampMixin, WriteBase):
    __tablename__ = "write_payments"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="ck_write_payments_amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("write_orders.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        SAEnum(PaymentStatus, native_enum=False, length=32, validate_strings=True),
        default=PaymentStatus.PENDING,
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    order: Mapped[OrderModel] = relationship(back_populates="payment")


class NotificationModel(TimestampMixin, WriteBase):
    __tablename__ = "write_notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("write_customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("write_orders.id", ondelete="SET NULL"), nullable=True
    )
    type: Mapped[NotificationType] = mapped_column(
        SAEnum(NotificationType, native_enum=False, length=32, validate_strings=True),
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(String(20), default="email", nullable=False)
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[NotificationStatus] = mapped_column(
        SAEnum(NotificationStatus, native_enum=False, length=32, validate_strings=True),
        default=NotificationStatus.SENT,
        nullable=False,
    )
