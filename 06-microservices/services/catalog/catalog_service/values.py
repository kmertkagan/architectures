"""Exact money value object and offset pagination for the catalog service."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Generic, TypeVar

from catalog_service.errors import ValidationError

CENTS_PER_UNIT = Decimal("100")
T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Money:
    cents: int

    def __post_init__(self) -> None:
        if not isinstance(self.cents, int):
            raise ValidationError("Money must be expressed in integer cents")
        if self.cents < 0:
            raise ValidationError("Money cannot be negative")

    @classmethod
    def zero(cls) -> "Money":
        return cls(0)

    @classmethod
    def from_cents(cls, cents: int) -> "Money":
        return cls(cents)

    @classmethod
    def from_amount(cls, amount: Decimal | str | int) -> "Money":
        if not isinstance(amount, Decimal):
            amount = Decimal(str(amount))
        cents = amount * CENTS_PER_UNIT
        if cents != cents.to_integral_value():
            raise ValidationError("Amount must have at most two decimal places")
        if cents < 0:
            raise ValidationError("Money cannot be negative")
        return cls(int(cents))

    @property
    def amount(self) -> Decimal:
        return (Decimal(self.cents) / CENTS_PER_UNIT).quantize(Decimal("0.01"))

    def format(self) -> str:
        return f"{self.amount:.2f}"


@dataclass(frozen=True, slots=True)
class PageResult(Generic[T]):
    items: list[T]
    total: int
