"""Persistence model owned by the customers service."""

from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from customer_service.database import Base, TimestampMixin


class CustomerModel(TimestampMixin, Base):
    __tablename__ = "customers_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(
        String(320), unique=True, index=True, nullable=False
    )
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
