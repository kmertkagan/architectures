"""Value objects: small, immutable types that protect their own invariants.

Money is stored as integer minor units. Floating point is never used for
prices: 0.1 + 0.2 is not 0.3 in binary floating point, and SQLite has no exact
DECIMAL storage class. An Email is normalised once, at construction time, so
no use case has to remember to lowercase it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from app.core.domain.exceptions import ValidationError

CENTS_PER_UNIT = Decimal("100")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True, slots=True)
class Money:
    """An exact non-negative amount in cents."""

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
        """Convert a two-decimal amount such as Decimal('19.99') to 1999 cents."""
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
        """Decimal view with exactly two decimal places."""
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
class Email:
    """A normalised email address (trimmed and lowercase)."""

    value: str

    def __post_init__(self) -> None:
        normalized = self.value.strip().lower()
        if not _EMAIL_PATTERN.match(normalized):
            raise ValidationError(
                "Email address is not valid", details={"email": self.value}
            )
        object.__setattr__(self, "value", normalized)

    def __str__(self) -> str:
        return self.value
