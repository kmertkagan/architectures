"""Persistence model owned by the payments service."""

from __future__ import annotations

from sqlalchemy import CheckConstraint, Enum as SAEnum, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from payment_service.database import Base, TimestampMixin
from payment_service.domain import PaymentStatus


class PaymentModel(TimestampMixin, Base):
    __tablename__ = "payments_charges"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="ck_payments_charges_amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # One payment per order. The unique constraint is the only cross-service
    # safety net the lab has; there is no distributed transaction.
    order_id: Mapped[int] = mapped_column(unique=True, index=True, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        SAEnum(PaymentStatus, native_enum=False, length=32, validate_strings=True),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
