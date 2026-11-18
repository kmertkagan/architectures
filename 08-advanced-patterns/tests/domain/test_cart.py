"""Cart and cart-item domain tests."""

from __future__ import annotations

import pytest

from app.modules.ordering.domain import Cart, CartItem
from app.shared.errors import BusinessRuleViolation, ValidationError
from tests.fakes import NOW


def _cart() -> Cart:
    return Cart(id=1, customer_id=1, created_at=NOW, updated_at=NOW)


def test_add_item_appends_and_aggregates() -> None:
    cart = _cart()
    cart.add_item(10, 2, NOW)
    cart.add_item(10, 3, NOW)

    assert len(cart.items) == 1
    assert cart.items[0].quantity == 5
    assert cart.updated_at == NOW


def test_change_quantity_requires_existing_item() -> None:
    cart = _cart()
    with pytest.raises(BusinessRuleViolation) as error:
        cart.change_quantity(99, 1, NOW)
    assert error.value.details["reason"] == "missing_cart_item"


def test_change_quantity_updates_item() -> None:
    cart = _cart()
    cart.add_item(10, 2, NOW)
    cart.change_quantity(10, 7, NOW)
    assert cart.find_item(10).quantity == 7


def test_remove_and_clear() -> None:
    cart = _cart()
    cart.add_item(10, 1, NOW)
    cart.add_item(20, 1, NOW)
    cart.remove_item(10, NOW)
    assert [item.product_id for item in cart.items] == [20]

    cart.clear(NOW)
    assert cart.items == []


def test_cart_item_requires_positive_quantity() -> None:
    with pytest.raises(ValidationError):
        CartItem(product_id=1, quantity=0)
