"""Payment request/response schemas.

The payment "gateway" is simulated. A real integration would accept a token
from a provider's client-side SDK, never a raw card number.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.ordering.contract import PaymentSnapshot
from app.shared.money import Money


class PaymentRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    card_number: str = Field(min_length=13, max_length=19)
    card_holder: str = Field(min_length=2, max_length=120)

    @field_validator("card_number", mode="before")
    @classmethod
    def normalize_card_number(cls, value: object) -> object:
        if isinstance(value, str):
            return value.replace(" ", "").replace("-", "")
        return value

    @field_validator("card_number")
    @classmethod
    def validate_card_number(cls, value: str) -> str:
        if not value.isdigit():
            raise ValueError("card_number must contain digits only")
        return value


class PaymentRead(BaseModel):
    status: str
    provider: str
    provider_reference: str | None
    failure_reason: str | None
    amount: Decimal
    created_at: datetime

    @classmethod
    def from_snapshot(cls, payment: PaymentSnapshot) -> "PaymentRead":
        return cls(
            status=payment.status.value,
            provider=payment.provider,
            provider_reference=payment.provider_reference,
            failure_reason=payment.failure_reason,
            amount=Money.from_cents(payment.amount_cents).amount,
            created_at=payment.created_at,
        )
