"""Cart entity behaviour: merging, stock boundaries and current pricing."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.core.domain.entities.cart import Cart
from app.core.domain.exceptions import BusinessRuleViolation
from app.core.domain.value_objects import Money
from tests.domain.builders import NOW, make_product


def _cart() -> Cart:
    return Cart(
        id=1,
        customer_id=1,
        items=[],
        created_at=NOW,
        updated_at=NOW,
    )


def test_adding_the_same_product_merges_quantities() -> None:
    cart = _cart()
    product = make_product()

    cart.add_product(product, 1, NOW)
    cart.add_product(product, 2, NOW + timedelta(seconds=1))

    assert len(cart.items) == 1
    assert cart.items[0].quantity == 3


def test_cart_total_uses_current_product_price() -> None:
    cart = _cart()
    product = make_product(price="10.00")
    cart.add_product(product, 2, NOW)

    product.price = Money.from_amount(Decimal("11.00"))

    assert cart.total.amount == Decimal("22.00")


def test_cart_respects_stock_boundaries() -> None:
    cart = _cart()
    product = make_product(stock=2)

    with pytest.raises(BusinessRuleViolation) as exc_info:
        cart.add_product(product, 3, NOW)

    details = exc_info.value.details or {}
    assert details["reason"] == "insufficient_stock"
    assert details["available"] == 2
    assert details["requested"] == 3


def test_merged_quantity_is_checked_against_stock() -> None:
    cart = _cart()
    product = make_product(stock=3)
    cart.add_product(product, 2, NOW)

    with pytest.raises(BusinessRuleViolation):
        cart.add_product(product, 2, NOW)


def test_inactive_product_cannot_be_added() -> None:
    cart = _cart()
    product = make_product(is_active=False)

    with pytest.raises(BusinessRuleViolation) as exc_info:
        cart.add_product(product, 1, NOW)

    assert (exc_info.value.details or {})["reason"] == "product_unavailable"


def test_change_quantity_and_remove() -> None:
    cart = _cart()
    product = make_product(stock=10)
    cart.add_product(product, 1, NOW)

    cart.change_quantity(product, 4, NOW)
    assert cart.items[0].quantity == 4

    cart.remove_product(product.id or 0, NOW)
    assert cart.items == []


def test_clear_removes_every_line() -> None:
    cart = _cart()
    cart.add_product(make_product(product_id=1), 1, NOW)
    cart.add_product(make_product(product_id=2, name="Other"), 1, NOW)

    cart.clear(NOW)

    assert cart.items == []
    assert cart.total.cents == 0
