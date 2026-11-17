"""Deterministic test doubles for the ports the CQRS application injects."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

from app.write.events import ProjectionEvent
from app.write.payments import PaymentResult

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


class FakeClock:
    def __init__(self, now: datetime = NOW) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: int = 1) -> None:
        self._now += timedelta(seconds=seconds)


@dataclass(frozen=True)
class ChargeRequest:
    amount_cents: int
    card_number: str
    card_holder: str
    order_reference: str


@dataclass(frozen=True)
class RefundRequest:
    provider_reference: str | None
    amount_cents: int


class FakePaymentGateway:
    """Same decline rule as the production adapter, with inspectable calls."""

    provider_name = "simulated"
    DECLINE_CARD_SUFFIX = "0002"

    def __init__(self) -> None:
        self.charges: list[ChargeRequest] = []
        self.refunds: list[RefundRequest] = []

    def charge(
        self,
        *,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentResult:
        self.charges.append(
            ChargeRequest(
                amount_cents=amount_cents,
                card_number=card_number,
                card_holder=card_holder,
                order_reference=order_reference,
            )
        )
        digits = re.sub(r"\D", "", card_number)
        if amount_cents <= 0:
            return PaymentResult(success=False, failure_reason="invalid_amount")
        if digits.endswith(self.DECLINE_CARD_SUFFIX):
            return PaymentResult(success=False, failure_reason="card_declined")
        return PaymentResult(success=True, reference=f"SIM-FAKE-{len(self.charges):04d}")

    def refund(self, *, provider_reference: str | None, amount_cents: int) -> bool:
        self.refunds.append(
            RefundRequest(provider_reference=provider_reference, amount_cents=amount_cents)
        )
        return True


class FailingProjector:
    """A projector that breaks after the write transaction has committed."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error or RuntimeError("read database unavailable")
        self.batches: list[list[ProjectionEvent]] = []

    def apply(self, events: Iterable[ProjectionEvent]) -> None:
        self.batches.append(list(events))
        raise self.error


class RecordingProjector:
    """A projector double that records events without touching the read DB."""

    def __init__(self) -> None:
        self.batches: list[list[ProjectionEvent]] = []

    def apply(self, events: Iterable[ProjectionEvent]) -> None:
        self.batches.append(list(events))
