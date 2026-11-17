"""Persistence model owned by the catalog service."""

from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from catalog_service.database import Base, TimestampMixin


class ProductModel(TimestampMixin, Base):
    __tablename__ = "catalog_products"
    __table_args__ = (
        CheckConstraint("price_cents > 0", name="ck_catalog_products_price_positive"),
        CheckConstraint(
            "stock_quantity >= 0", name="ck_catalog_products_stock_non_negative"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    stock_quantity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
