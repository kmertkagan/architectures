"""Payments application service with a deterministic simulated provider.

The ordering service does not contain card rules or provider details. It calls
this service over HTTP and stores only the order it owns. That is the point of
the split: payment state has one owner.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from payment_service.clock import Clock
from payment_service.domain import Payment, PaymentStatus
from payment_service.errors import BusinessRuleViolation, NotFoundError
from payment_service.repository import PaymentRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PaymentSnapshot:
    order_id: int
    status: PaymentStatus
    provider: str
    provider_reference: str | None
    failure_reason: str | None
    amount_cents: int
    created_at: datetime


class PaymentService:
    provider_name = "simulated"
    DECLINE_CARD_SUFFIX = "0002"

    def __init__(self, repository: PaymentRepository, clock: Clock) -> None:
        self.repository = repository
        self.clock = clock

    def charge(
        self,
        *,
        order_id: int,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentSnapshot:
        """Charge once per order.

        A retry with the same ``order_id`` returns the stored outcome instead of
        charging the card twice. This is a business-key idempotency guard, not a
        general idempotency store; Phase 8 addresses retries and message
        redelivery.
        """
        existing = self.repository.get_by_order(order_id)
        if existing is not None:
            return self._snapshot(existing)

        if amount_cents <= 0:
            raise BusinessRuleViolation(
                "Payment amount must be positive",
                details={"reason": "invalid_amount", "order_id": order_id},
            )

        digits = re.sub(r"\D", "", card_number)
        now = self.clock.now()
        declined = digits.endswith(self.DECLINE_CARD_SUFFIX)
        logger.info(
            "Simulated charge order=%s amount_cents=%s card=****%s holder=%s",
            order_reference,
            amount_cents,
            digits[-4:],
            card_holder,
        )

        payment = Payment(
            id=None,
            order_id=order_id,
            amount_cents=amount_cents,
            status=PaymentStatus.FAILED if declined else PaymentStatus.SUCCESS,
            provider=self.provider_name,
            provider_reference=None if declined else f"SIM-{uuid4().hex[:12].upper()}",
            failure_reason="card_declined" if declined else None,
            created_at=now,
            updated_at=now,
        )
        self.repository.add(payment)
        return self._snapshot(payment)

    def get_by_order(self, order_id: int) -> PaymentSnapshot:
        payment = self.repository.get_by_order(order_id)
        if payment is None:
            raise NotFoundError.for_resource("payment for order", order_id)
        return self._snapshot(payment)

    def refund(self, order_id: int) -> PaymentSnapshot:
        payment = self.repository.get_by_order(order_id)
        if payment is None:
            raise NotFoundError.for_resource("payment for order", order_id)
        if payment.status == PaymentStatus.REFUNDED:
            return self._snapshot(payment)
        if payment.status != PaymentStatus.SUCCESS:
            raise BusinessRuleViolation(
                "Only a successful payment can be refunded",
                details={
                    "reason": "invalid_payment_state",
                    "order_id": order_id,
                    "status": payment.status.value,
                },
            )

        logger.info(
            "Simulated refund order=%s reference=%s amount_cents=%s",
            order_id,
            payment.provider_reference,
            payment.amount_cents,
        )
        payment.status = PaymentStatus.REFUNDED
        payment.updated_at = self.clock.now()
        self.repository.save(payment)
        return self._snapshot(payment)

    @staticmethod
    def _snapshot(payment: Payment) -> PaymentSnapshot:
        return PaymentSnapshot(
            order_id=payment.order_id,
            status=payment.status,
            provider=payment.provider,
            provider_reference=payment.provider_reference,
            failure_reason=payment.failure_reason,
            amount_cents=payment.amount_cents,
            created_at=payment.created_at,
        )
