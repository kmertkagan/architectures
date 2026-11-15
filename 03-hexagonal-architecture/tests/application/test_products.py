"""Product use cases on in-memory fakes."""

from decimal import Decimal

import pytest

from app.core.application.commands import (
    CreateProduct,
    ListProducts,
    SetStock,
    UpdateProduct,
    UNSET,
)
from app.core.application.exceptions import NotFoundError


def _create(product_uc, *, name: str = "Widget", price: str = "10.00", stock: int = 5):
    return product_uc.create.execute(
        CreateProduct(
            name=name,
            description=None,
            price=Decimal(price),
            stock_quantity=stock,
        )
    )


def test_create_product_converts_money(product_uc) -> None:
    product = _create(product_uc, price="129.90", stock=10)

    assert product.id == 1
    assert product.price.cents == 12990
    assert product.is_active is True


def test_list_products_paginates_searches_and_filters(product_uc) -> None:
    _create(product_uc, name="Mechanical Keyboard")
    _create(product_uc, name="Wireless Mouse")
    _create(product_uc, name="USB Cable")
    inactive = _create(product_uc, name="Retired")
    product_uc.update.execute(
        UpdateProduct(product_id=inactive.id, is_active=False)
    )

    page = product_uc.list.execute(ListProducts(limit=2, offset=1))
    assert page.total == 4
    assert len(page.items) == 2

    search = product_uc.list.execute(ListProducts(search="mouse"))
    assert search.total == 1
    assert search.items[0].name == "Wireless Mouse"

    active = product_uc.list.execute(ListProducts(is_active=True))
    assert active.total == 3


def test_update_product_and_stock(product_uc) -> None:
    product = _create(product_uc, price="10.00", stock=5)

    updated = product_uc.update.execute(
        UpdateProduct(
            product_id=product.id,
            name="Updated Widget",
            price=Decimal("12.50"),
            description="A longer description",
        )
    )
    restocked = product_uc.set_stock.execute(
        SetStock(product_id=product.id, stock_quantity=42)
    )

    assert updated.price.cents == 1250
    assert updated.description == "A longer description"
    assert restocked.stock_quantity == 42


def test_update_only_touches_sent_fields(product_uc) -> None:
    product = _create(product_uc, price="10.00", stock=5)

    updated = product_uc.update.execute(
        UpdateProduct(product_id=product.id, is_active=False)
    )

    assert updated.is_active is False
    assert updated.price.cents == 1000
    assert updated.stock_quantity == 5


def test_description_can_be_cleared(product_uc) -> None:
    product = _create(product_uc)
    product_uc.update.execute(
        UpdateProduct(product_id=product.id, description="Original")
    )

    cleared = product_uc.update.execute(
        UpdateProduct(product_id=product.id, description=None)
    )

    assert cleared.description is None


def test_missing_product_raises_not_found(product_uc) -> None:
    with pytest.raises(NotFoundError):
        product_uc.get.execute(999)
    with pytest.raises(NotFoundError):
        product_uc.update.execute(
            UpdateProduct(product_id=999, name="Missing", description=UNSET)
        )
    with pytest.raises(NotFoundError):
        product_uc.set_stock.execute(SetStock(product_id=999, stock_quantity=1))
