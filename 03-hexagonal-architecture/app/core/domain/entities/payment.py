"""Payment entity: a record of one attempt against the payment port."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.core.domain.enums import PaymentStatus
from app.core.domain.value_objects import Money


@dataclass(slots=True)
class Payment:
    id: int | None
    order_id: int
    amount: Money
    status: PaymentStatus
    provider: str
    provider_reference: str | None
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def create_pending(
        cls,
        *,
        order_id: int,
        amount: Money,
        provider: str,
        now: datetime,
    ) -> "Payment":
        return cls(
            id=None,
            order_id=order_id,
            amount=amount,
            status=PaymentStatus.PENDING,
            provider=provider,
            provider_reference=None,
            failure_reason=None,
            created_at=now,
            updated_at=now,
        )

    def mark_succeeded(self, reference: str, now: datetime) -> None:
        self.status = PaymentStatus.SUCCESS
        self.provider_reference = reference
        self.failure_reason = None
        self.touch(now)

    def mark_failed(self, reason: str, now: datetime) -> None:
        self.status = PaymentStatus.FAILED
        self.provider_reference = None
        self.failure_reason = reason
        self.touch(now)

    def mark_refunded(self, now: datetime) -> None:
        self.status = PaymentStatus.REFUNDED
        self.touch(now)

    def touch(self, now: datetime) -> None:
        self.updated_at = now
