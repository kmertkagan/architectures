"""Cart service tests."""

from decimal import Decimal

import pytest

from app.schemas.cart import CartItemAdd, CartItemUpdate
from app.schemas.customer import CustomerCreate
from app.schemas.product import ProductCreate, ProductUpdate
from app.services.exceptions import ConflictError, NotFoundError


def _customer(customer_service, email: str = "buyer@example.com"):
    return customer_service.create(CustomerCreate(name="Buyer", email=email))


def _product(product_service, *, price: str = "10.00", stock: int = 5):
    return product_service.create(
        ProductCreate(
            name="Widget",
            price=Decimal(price),
            stock_quantity=stock,
        )
    )


def test_add_item_computes_total(customer_service, product_service, cart_service) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, price="12.50", stock=5)

    cart = cart_service.add_item(
        customer.id, CartItemAdd(product_id=product.id, quantity=2)
    )

    assert len(cart.items) == 1
    assert cart.items[0].quantity == 2
    assert cart.items[0].unit_price == Decimal("12.50")
    assert cart.total == Decimal("25.00")


def test_adding_same_product_merges_quantities(
    customer_service, product_service, cart_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service)
    cart_service.add_item(customer.id, CartItemAdd(product_id=product.id, quantity=1))

    cart = cart_service.add_item(
        customer.id, CartItemAdd(product_id=product.id, quantity=2)
    )

    assert len(cart.items) == 1
    assert cart.items[0].quantity == 3


def test_update_and_remove_items(customer_service, product_service, cart_service) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, stock=10)
    cart_service.add_item(customer.id, CartItemAdd(product_id=product.id, quantity=1))

    cart = cart_service.update_item(
        customer.id, product.id, CartItemUpdate(quantity=4)
    )
    assert cart.items[0].quantity == 4

    cart = cart_service.remove_item(customer.id, product.id)
    assert len(cart.items) == 0
    assert cart.total == Decimal("0.00")


def test_add_more_than_stock_is_rejected(
    customer_service, product_service, cart_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, stock=2)

    with pytest.raises(ConflictError) as exc_info:
        cart_service.add_item(
            customer.id, CartItemAdd(product_id=product.id, quantity=3)
        )

    assert exc_info.value.details["reason"] == "insufficient_stock"
    assert exc_info.value.details["available"] == 2


def test_add_inactive_product_is_rejected(
    customer_service, product_service, cart_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service)
    product_service.update(product.id, ProductUpdate(is_active=False))

    with pytest.raises(ConflictError) as exc_info:
        cart_service.add_item(
            customer.id, CartItemAdd(product_id=product.id, quantity=1)
        )

    assert exc_info.value.details["reason"] == "product_unavailable"


def test_update_beyond_stock_is_rejected(
    customer_service, product_service, cart_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, stock=3)
    cart_service.add_item(customer.id, CartItemAdd(product_id=product.id, quantity=1))

    with pytest.raises(ConflictError):
        cart_service.update_item(
            customer.id, product.id, CartItemUpdate(quantity=4)
        )


def test_cart_total_follows_current_product_price(
    customer_service, product_service, cart_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, price="10.00")
    cart_service.add_item(customer.id, CartItemAdd(product_id=product.id, quantity=1))

    product_service.update(product.id, ProductUpdate(price=Decimal("12.00")))
    cart = cart_service.get(customer.id)

    assert cart.total == Decimal("12.00")


def test_unknown_customer_product_or_item(
    customer_service, product_service, cart_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service)

    with pytest.raises(NotFoundError):
        cart_service.get(999)

    with pytest.raises(NotFoundError):
        cart_service.add_item(999, CartItemAdd(product_id=product.id, quantity=1))

    with pytest.raises(NotFoundError):
        cart_service.add_item(
            customer.id, CartItemAdd(product_id=999, quantity=1)
        )

    with pytest.raises(NotFoundError):
        cart_service.remove_item(customer.id, product.id)
