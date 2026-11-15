"""Money conversion tests: the part most likely to suffer float bugs."""

from decimal import Decimal

import pytest

from app.money import format_cents, from_cents, to_cents


def test_to_cents_rounds_exact_amounts() -> None:
    assert to_cents(Decimal("19.99")) == 1999
    assert to_cents(Decimal("0.01")) == 1
    assert to_cents(Decimal("1000")) == 100_000


@pytest.mark.parametrize("amount", ["0.001", "10.999", "-1.005"])
def test_to_cents_rejects_fractional_cents(amount: str) -> None:
    with pytest.raises(ValueError):
        to_cents(Decimal(amount))


def test_from_cents_always_has_two_decimals() -> None:
    assert from_cents(1999) == Decimal("19.99")
    assert from_cents(5) == Decimal("0.05")
    assert str(from_cents(1000)) == "10.00"


def test_format_cents_is_human_readable() -> None:
    assert format_cents(25980) == "259.80"
    assert format_cents(1) == "0.01"


def test_round_trip_preserves_value() -> None:
    for cents in (0, 1, 99, 100, 123456):
        assert to_cents(from_cents(cents)) == cents
