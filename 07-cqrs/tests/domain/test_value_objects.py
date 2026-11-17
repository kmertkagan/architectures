"""Money and Email value-object tests."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.shared.errors import ValidationError
from app.shared.money import Email, Money


def test_money_from_cents_and_amount() -> None:
    assert Money.from_cents(1999).cents == 1999
    assert Money.from_amount(Decimal("19.99")).cents == 1999
    assert Money.from_amount("0.05").cents == 5


def test_money_rejects_fractional_cents() -> None:
    with pytest.raises(ValidationError):
        Money.from_amount(Decimal("1.001"))


def test_money_rejects_negative_and_non_integer() -> None:
    with pytest.raises(ValidationError):
        Money(-1)
    with pytest.raises(ValidationError):
        Money(1.5)  # type: ignore[arg-type]


def test_money_arithmetic_and_formatting() -> None:
    price = Money.from_cents(1299)
    assert (price + price).cents == 2598
    assert price.multiply(3).cents == 3897
    assert price.amount == Decimal("12.99")
    assert price.format() == "12.99"
    assert str(price) == "12.99"


def test_money_multiply_rejects_negative_quantity() -> None:
    with pytest.raises(ValidationError):
        Money(100).multiply(-1)


def test_email_is_trimmed_and_lowercased() -> None:
    email = Email("  Ada@Example.COM  ")
    assert email.value == "ada@example.com"
    assert str(email) == "ada@example.com"


@pytest.mark.parametrize("value", ["not-an-email", "a@b", "a b@example.com", ""])
def test_email_rejects_invalid_values(value: str) -> None:
    with pytest.raises(ValidationError):
        Email(value)
