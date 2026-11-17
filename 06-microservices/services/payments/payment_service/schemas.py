"""HTTP schemas for the payments service."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from payment_service.domain import PaymentStatus
from payment_service.service import PaymentSnapshot


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class ChargeRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    order_id: int = Field(gt=0)
    amount_cents: int = Field(gt=0)
    card_number: str = Field(min_length=13, max_length=19)
    card_holder: str = Field(min_length=2, max_length=120)
    order_reference: str = Field(min_length=1, max_length=100)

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
    order_id: int
    status: PaymentStatus
    provider: str
    provider_reference: str | None
    failure_reason: str | None
    amount: Decimal
    created_at: datetime

    @classmethod
    def from_snapshot(cls, payment: PaymentSnapshot) -> "PaymentRead":
        return cls(
            order_id=payment.order_id,
            status=payment.status,
            provider=payment.provider,
            provider_reference=payment.provider_reference,
            failure_reason=payment.failure_reason,
            amount=(Decimal(payment.amount_cents) / Decimal(100)).quantize(
                Decimal("0.01")
            ),
            created_at=payment.created_at,
        )
