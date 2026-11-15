"""A simulated payment provider.

The goal is to teach the orchestration around payments, not to integrate a real
gateway. The rule is deterministic so tests and demos can reproduce declines:
any card number ending in 0002 is declined, everything else succeeds.
"""

import logging
import re
from dataclasses import dataclass
from uuid import uuid4

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PaymentResult:
    success: bool
    reference: str | None = None
    failure_reason: str | None = None


class SimulatedPaymentGateway:
    provider_name = "simulated"
    DECLINE_CARD_SUFFIX = "0002"

    def charge(
        self,
        *,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentResult:
        digits = re.sub(r"\D", "", card_number)
        logger.info(
            "Simulated charge order=%s amount_cents=%s card=****%s holder=%s",
            order_reference,
            amount_cents,
            digits[-4:],
            card_holder,
        )

        if amount_cents <= 0:
            return PaymentResult(success=False, failure_reason="invalid_amount")
        if digits.endswith(self.DECLINE_CARD_SUFFIX):
            return PaymentResult(success=False, failure_reason="card_declined")

        return PaymentResult(
            success=True,
            reference=f"SIM-{uuid4().hex[:12].upper()}",
        )

    def refund(self, *, provider_reference: str | None, amount_cents: int) -> bool:
        """Simulated refund. A real provider call could fail, which is one of
        the reasons distributed workflows need compensations and retries."""
        logger.info(
            "Simulated refund reference=%s amount_cents=%s",
            provider_reference,
            amount_cents,
        )
        return True
