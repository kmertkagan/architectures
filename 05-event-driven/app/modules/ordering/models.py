"""Ordering module persistence models.

Tables are prefixed with ``ordering_``. ``customer_id`` and ``product_id`` are
plain integers: they identify rows in other modules, but the database does not
enforce those references. That is the trade-off that keeps module schemas
independent.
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
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.modules.ordering.contract import OrderStatus, PaymentStatus
from app.shared.database import Base, TimestampMixin, UTCDateTime


class CartModel(TimestampMixin, Base):
    __tablename__ = "ordering_carts"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(unique=True, nullable=False)
    items: Mapped[list["CartItemModel"]] = relationship(
        back_populates="cart", cascade="all, delete-orphan", order_by="CartItemModel.id"
    )


class CartItemModel(TimestampMixin, Base):
    __tablename__ = "ordering_cart_items"
    __table_args__ = (
        UniqueConstraint("cart_id", "product_id", name="uq_ordering_cart_items"),
        CheckConstraint("quantity > 0", name="ck_ordering_cart_items_quantity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cart_id: Mapped[int] = mapped_column(
        ForeignKey("ordering_carts.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    cart: Mapped[CartModel] = relationship(back_populates="items")


class OrderModel(TimestampMixin, Base):
    __tablename__ = "ordering_orders"
    __table_args__ = (
        CheckConstraint("total_cents >= 0", name="ck_ordering_orders_total"),
        Index("ix_ordering_orders_customer_created", "customer_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(nullable=False)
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


class OrderItemModel(TimestampMixin, Base):
    __tablename__ = "ordering_order_items"
    __table_args__ = (
        CheckConstraint("unit_price_cents > 0", name="ck_ordering_order_items_price"),
        CheckConstraint("quantity > 0", name="ck_ordering_order_items_quantity"),
        CheckConstraint("line_total_cents > 0", name="ck_ordering_order_items_total"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("ordering_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(nullable=False)
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    order: Mapped[OrderModel] = relationship(back_populates="items")


class PaymentModel(TimestampMixin, Base):
    __tablename__ = "ordering_payments"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="ck_ordering_payments_amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("ordering_orders.id", ondelete="CASCADE"), nullable=False, index=True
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
