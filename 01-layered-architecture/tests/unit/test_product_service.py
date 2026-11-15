"""Product service tests."""

from decimal import Decimal

import pytest

from app.schemas.product import ProductCreate, ProductUpdate, StockUpdate
from app.services.exceptions import NotFoundError


def _create(
    product_service,
    *,
    name: str = "Widget",
    price: str = "10.00",
    stock: int = 5,
    description: str | None = None,
):
    return product_service.create(
        ProductCreate(
            name=name,
            price=Decimal(price),
            stock_quantity=stock,
            description=description,
        )
    )


def test_create_stores_price_as_integer_cents(product_service) -> None:
    product = _create(product_service, price="129.90")

    assert product.price_cents == 12990
    assert product.price == Decimal("129.90")
    assert product.is_active is True


def test_list_supports_pagination(product_service) -> None:
    _create(product_service, name="Alpha")
    _create(product_service, name="Beta")
    _create(product_service, name="Gamma")

    items, total = product_service.list(limit=2, offset=0)

    assert total == 3
    assert [item.name for item in items] == ["Alpha", "Beta"]

    items, total = product_service.list(limit=2, offset=2)
    assert total == 3
    assert [item.name for item in items] == ["Gamma"]


def test_list_supports_case_insensitive_search(product_service) -> None:
    _create(product_service, name="Mechanical Keyboard")
    _create(product_service, name="Wireless Mouse")

    items, total = product_service.list(limit=20, offset=0, search="keyb")

    assert total == 1
    assert items[0].name == "Mechanical Keyboard"


def test_list_filters_by_active_flag(product_service) -> None:
    active = _create(product_service, name="Active")
    inactive = _create(product_service, name="Inactive")
    product_service.update(inactive.id, ProductUpdate(is_active=False))

    active_items, active_total = product_service.list(
        limit=20, offset=0, is_active=True
    )
    inactive_items, inactive_total = product_service.list(
        limit=20, offset=0, is_active=False
    )

    assert active_total == 1 and active_items[0].id == active.id
    assert inactive_total == 1 and inactive_items[0].id == inactive.id


def test_update_price_and_clear_description(product_service) -> None:
    product = _create(product_service, description="Old description")

    updated = product_service.update(
        product.id,
        ProductUpdate(price=Decimal("12.50"), description=None),
    )

    assert updated.price_cents == 1250
    assert updated.description is None


def test_set_stock_replaces_the_value(product_service) -> None:
    product = _create(product_service, stock=5)

    updated = product_service.set_stock(
        product.id, StockUpdate(stock_quantity=25)
    )

    assert updated.stock_quantity == 25


def test_missing_product_raises_not_found(product_service) -> None:
    with pytest.raises(NotFoundError):
        product_service.get(999)

    with pytest.raises(NotFoundError):
        product_service.update(999, ProductUpdate(name="Nope"))

    with pytest.raises(NotFoundError):
        product_service.set_stock(999, StockUpdate(stock_quantity=1))
