"""Persistence models owned by the ordering service.

There is no payments table. ``customer_id`` and ``product_id`` are plain
integers: they reference rows that live in other databases, and this database
must not pretend it can enforce them.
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

from ordering_service.database import Base, TimestampMixin, UTCDateTime
from ordering_service.domain import OrderStatus


class CartModel(TimestampMixin, Base):
    __tablename__ = "ordering_carts"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(unique=True, nullable=False)
    items: Mapped[list["CartItemModel"]] = relationship(
        back_populates="cart",
        cascade="all, delete-orphan",
        order_by="CartItemModel.id",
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
    cancelled_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )

    items: Mapped[list["OrderItemModel"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="OrderItemModel.id",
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
        ForeignKey("ordering_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[int] = mapped_column(nullable=False)
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    order: Mapped[OrderModel] = relationship(back_populates="items")
