"""Payment record and status vocabulary."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class PaymentStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


@dataclass(slots=True)
class Payment:
    id: int | None
    order_id: int
    amount_cents: int
    status: PaymentStatus
    provider: str
    provider_reference: str | None
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime
