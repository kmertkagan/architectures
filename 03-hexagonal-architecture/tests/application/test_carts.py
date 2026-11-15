"""Cart use cases on in-memory fakes."""

from decimal import Decimal

import pytest

from app.core.application.commands import (
    AddCartItem,
    CreateCustomer,
    CreateProduct,
    RemoveCartItem,
    UpdateCartItem,
    UpdateProduct,
)
from app.core.application.exceptions import NotFoundError
from app.core.domain.exceptions import BusinessRuleViolation


def _setup(customer_uc, product_uc, *, stock: int = 10, price: str = "10.00"):
    customer = customer_uc.create.execute(
        CreateCustomer(name="Buyer", email="buyer@example.com")
    )
    product = product_uc.create.execute(
        CreateProduct(
            name="Widget",
            description=None,
            price=Decimal(price),
            stock_quantity=stock,
        )
    )
    return customer, product


def test_new_customer_has_an_empty_cart(cart_uc, customer_uc, product_uc) -> None:
    customer, _ = _setup(customer_uc, product_uc)

    cart = cart_uc.get.execute(customer.id)

    assert cart.items == []
    assert cart.total.cents == 0


def test_add_update_and_remove_cart_items(cart_uc, customer_uc, product_uc) -> None:
    customer, product = _setup(customer_uc, product_uc, price="12.50", stock=5)

    added = cart_uc.add.execute(
        AddCartItem(customer_id=customer.id, product_id=product.id, quantity=2)
    )
    updated = cart_uc.update.execute(
        UpdateCartItem(
            customer_id=customer.id, product_id=product.id, quantity=3
        )
    )
    removed = cart_uc.remove.execute(
        RemoveCartItem(customer_id=customer.id, product_id=product.id)
    )

    assert added.total.amount == Decimal("25.00")
    assert updated.items[0].quantity == 3
    assert removed.items == []


def test_adding_same_product_merges_quantities(cart_uc, customer_uc, product_uc) -> None:
    customer, product = _setup(customer_uc, product_uc, stock=10)

    cart_uc.add.execute(
        AddCartItem(customer_id=customer.id, product_id=product.id, quantity=1)
    )
    cart = cart_uc.add.execute(
        AddCartItem(customer_id=customer.id, product_id=product.id, quantity=2)
    )

    assert len(cart.items) == 1
    assert cart.items[0].quantity == 3


def test_cart_respects_stock_boundaries(cart_uc, customer_uc, product_uc) -> None:
    customer, product = _setup(customer_uc, product_uc, stock=2)

    with pytest.raises(BusinessRuleViolation) as exc_info:
        cart_uc.add.execute(
            AddCartItem(
                customer_id=customer.id, product_id=product.id, quantity=3
            )
        )

    details = exc_info.value.details or {}
    assert details["reason"] == "insufficient_stock"
    assert details["available"] == 2


def test_cart_uses_current_price(cart_uc, customer_uc, product_uc) -> None:
    customer, product = _setup(customer_uc, product_uc, price="10.00")
    cart_uc.add.execute(
        AddCartItem(customer_id=customer.id, product_id=product.id, quantity=1)
    )

    product_uc.update.execute(
        UpdateProduct(product_id=product.id, price=Decimal("11.00"))
    )

    assert cart_uc.get.execute(customer.id).total.amount == Decimal("11.00")


def test_inactive_product_cannot_be_added(cart_uc, customer_uc, product_uc) -> None:
    customer, product = _setup(customer_uc, product_uc)
    product_uc.update.execute(
        UpdateProduct(product_id=product.id, is_active=False)
    )

    with pytest.raises(BusinessRuleViolation) as exc_info:
        cart_uc.add.execute(
            AddCartItem(
                customer_id=customer.id, product_id=product.id, quantity=1
            )
        )

    assert (exc_info.value.details or {})["reason"] == "product_unavailable"


def test_cart_not_found_cases(cart_uc, customer_uc, product_uc) -> None:
    customer, product = _setup(customer_uc, product_uc)

    with pytest.raises(NotFoundError):
        cart_uc.get.execute(999)
    with pytest.raises(NotFoundError):
        cart_uc.add.execute(
            AddCartItem(customer_id=customer.id, product_id=999, quantity=1)
        )
    with pytest.raises(NotFoundError):
        cart_uc.remove.execute(
            RemoveCartItem(customer_id=customer.id, product_id=product.id)
        )
