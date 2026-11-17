"""Exact money value object and offset pagination for the ordering service."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Generic, TypeVar

from ordering_service.errors import ValidationError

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

    @property
    def amount(self) -> Decimal:
        return (Decimal(self.cents) / CENTS_PER_UNIT).quantize(Decimal("0.01"))

    def add(self, other: "Money") -> "Money":
        return Money(self.cents + other.cents)

    def multiply(self, quantity: int) -> "Money":
        if quantity < 0:
            raise ValidationError("Quantity cannot be negative")
        return Money(self.cents * quantity)

    def format(self) -> str:
        return f"{self.amount:.2f}"

    def __add__(self, other: "Money") -> "Money":
        return self.add(other)

    def __mul__(self, quantity: int) -> "Money":
        return self.multiply(quantity)

    def __str__(self) -> str:
        return self.format()


@dataclass(frozen=True, slots=True)
class PageResult(Generic[T]):
    items: list[T]
    total: int
