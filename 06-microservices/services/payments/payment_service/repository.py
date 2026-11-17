"""Payments repository."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from payment_service.domain import Payment
from payment_service.models import PaymentModel


def to_payment(row: PaymentModel) -> Payment:
    return Payment(
        id=row.id,
        order_id=row.order_id,
        amount_cents=row.amount_cents,
        status=row.status,
        provider=row.provider,
        provider_reference=row.provider_reference,
        failure_reason=row.failure_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class PaymentRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_order(self, order_id: int) -> Payment | None:
        row = self.session.scalar(
            select(PaymentModel).where(PaymentModel.order_id == order_id)
        )
        return to_payment(row) if row is not None else None

    def add(self, payment: Payment) -> None:
        row = PaymentModel(
            order_id=payment.order_id,
            amount_cents=payment.amount_cents,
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
        if row is None:  # pragma: no cover
            raise LookupError(f"Payment {payment.id} is not persisted")
        row.status = payment.status
        row.provider_reference = payment.provider_reference
        row.failure_reason = payment.failure_reason
        row.updated_at = payment.updated_at
        self.session.flush()
