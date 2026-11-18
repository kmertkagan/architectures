"""Product entity tests."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.modules.catalog.domain import Product
from app.shared.errors import ValidationError
from app.shared.money import Money
from tests.fakes import NOW


def _product(
    *,
    name: str = "Mechanical Keyboard",
    price: str = "129.90",
    stock: int = 10,
) -> Product:
    return Product.create(
        name=name,
        description="A noisy keyboard",
        price=Money.from_amount(Decimal(price)),
        stock_quantity=stock,
        now=NOW,
    )


def test_create_product() -> None:
    product = _product()
    assert product.name == "Mechanical Keyboard"
    assert product.price.cents == 12990
    assert product.stock_quantity == 10
    assert product.is_active is True
    assert product.created_at == NOW


@pytest.mark.parametrize(
    ("name", "price", "stock"),
    [("A", "10.00", 1), ("Valid", "0", 1), ("Valid", "10.00", -1)],
)
def test_create_rejects_invalid_invariants(
    name: str, price: str, stock: int
) -> None:
    with pytest.raises(ValidationError):
        _product(name=name, price=price, stock=stock)


def test_update_methods_touch_timestamp() -> None:
    product = _product()
    later = NOW.replace(year=2027)
    product.rename("  Quiet Keyboard ", later)
    product.change_description(None, later)
    product.change_price(Money.from_cents(500), later)
    product.set_stock(3, later)
    product.set_active(False, later)

    assert product.name == "Quiet Keyboard"
    assert product.description is None
    assert product.price.cents == 500
    assert product.stock_quantity == 3
    assert product.is_active is False
    assert product.updated_at == later


def test_update_rejects_invalid_values() -> None:
    product = _product()
    with pytest.raises(ValidationError):
        product.change_price(Money.from_cents(0), NOW)
    with pytest.raises(ValidationError):
        product.set_stock(-1, NOW)


def test_can_fulfil_requires_active_and_enough_stock() -> None:
    product = _product(stock=2)
    assert product.can_fulfil(2) is True
    assert product.can_fulfil(3) is False
    product.set_active(False, NOW)
    assert product.can_fulfil(1) is False
