"""Money and Email value object tests: exact arithmetic and normalisation."""

from decimal import Decimal

import pytest

from app.core.domain.exceptions import ValidationError
from app.core.domain.value_objects import Email, Money


def test_money_converts_exact_amounts() -> None:
    assert Money.from_amount(Decimal("19.99")).cents == 1999
    assert Money.from_amount(Decimal("0.01")).cents == 1
    assert Money.from_amount("1000").cents == 100_000


@pytest.mark.parametrize("amount", ["0.001", "10.999"])
def test_money_rejects_fractional_cents(amount: str) -> None:
    with pytest.raises(ValidationError):
        Money.from_amount(Decimal(amount))


def test_money_rejects_negative_amounts() -> None:
    with pytest.raises(ValidationError):
        Money.from_amount(Decimal("-1.00"))
    with pytest.raises(ValidationError):
        Money(-1)


def test_money_amount_always_has_two_decimals() -> None:
    assert str(Money.from_cents(1999).amount) == "19.99"
    assert str(Money.from_cents(5).amount) == "0.05"
    assert str(Money.from_cents(1000).amount) == "10.00"


def test_money_format_and_arithmetic() -> None:
    assert Money.from_cents(25980).format() == "259.80"
    assert str(Money(1)) == "0.01"
    assert (Money(1999) + Money(1)).cents == 2000
    assert (Money(1999) * 3).cents == 5997


def test_money_round_trip_preserves_value() -> None:
    for cents in (0, 1, 99, 100, 123456):
        assert Money.from_amount(Money(cents).amount).cents == cents


def test_email_is_trimmed_and_lowercased() -> None:
    email = Email("  Ada@Example.COM ")

    assert email.value == "ada@example.com"
    assert str(email) == "ada@example.com"


@pytest.mark.parametrize("value", ["not-an-email", "a@b", "two@@example.com", ""])
def test_email_rejects_invalid_values(value: str) -> None:
    with pytest.raises(ValidationError):
        Email(value)
