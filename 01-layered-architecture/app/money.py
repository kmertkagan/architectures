"""Money helpers.

Money is stored as integer minor units (cents). Floating point must never be
used for prices: 0.1 + 0.2 is not 0.3 in binary floating point, and SQLite has
no exact DECIMAL storage class. Integers are exact everywhere.
"""

from decimal import Decimal

CENTS_PER_UNIT = Decimal("100")


def to_cents(amount: Decimal) -> int:
    """Convert a two-decimal amount such as Decimal('19.99') to 1999 cents."""
    if not isinstance(amount, Decimal):
        amount = Decimal(str(amount))

    cents = amount * CENTS_PER_UNIT
    if cents != cents.to_integral_value():
        raise ValueError("Amount must have at most two decimal places")
    return int(cents)


def from_cents(cents: int) -> Decimal:
    """Convert 1999 cents to Decimal('19.99')."""
    return (Decimal(cents) / CENTS_PER_UNIT).quantize(Decimal("0.01"))


def format_cents(cents: int) -> str:
    """Human-readable amount used in simulated notification bodies."""
    return f"{from_cents(cents):.2f}"
