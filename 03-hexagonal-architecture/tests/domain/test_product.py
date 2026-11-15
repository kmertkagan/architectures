"""Product invariants."""

from datetime import timedelta

import pytest

from app.core.domain.exceptions import ValidationError
from tests.domain.builders import NOW, make_product


def test_stock_cannot_become_negative() -> None:
    product = make_product(stock=1)

    with pytest.raises(ValidationError):
        product.set_stock(-1, NOW)

    assert product.stock_quantity == 1


def test_product_can_be_restocked_and_deactivated() -> None:
    product = make_product(stock=1)

    product.set_stock(7, NOW + timedelta(seconds=1))
    assert product.stock_quantity == 7

    product.set_active(False, NOW + timedelta(seconds=2))
    assert not product.can_fulfil(1)
