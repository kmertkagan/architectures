"""Customers module persistence model.

The table is prefixed with the module name. No other module is allowed to
declare a foreign key to it; cross-module references are plain integer IDs.
"""

from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.database import Base, TimestampMixin


class CustomerModel(TimestampMixin, Base):
    __tablename__ = "customers_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Stored lowercase by the domain Email value object so the unique
    # constraint is case-insensitive in practice.
    email: Mapped[str] = mapped_column(
        String(320), unique=True, index=True, nullable=False
    )
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
