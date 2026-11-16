"""The payment gateway port owned by the ordering module.

The simulated adapter lives in ``app.adapters.payments``. The ordering service
depends on this protocol, so tests can inject a deterministic gateway.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class PaymentResult:
    success: bool
    reference: str | None = None
    failure_reason: str | None = None


@runtime_checkable
class PaymentGateway(Protocol):
    provider_name: str

    def charge(
        self,
        *,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentResult: ...

    def refund(self, *, provider_reference: str | None, amount_cents: int) -> bool: ...
