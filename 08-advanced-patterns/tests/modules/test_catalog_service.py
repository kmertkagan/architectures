"""Catalog module tests through its public contract."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.shared.errors import NotFoundError


def _create(scope, **overrides):
    values = {
        "name": "Mechanical Keyboard",
        "description": "A noisy keyboard",
        "price": Decimal("129.90"),
        "stock_quantity": 10,
    }
    values.update(overrides)
    return scope.catalog.create_product(**values)


def test_create_and_get_product(scope) -> None:
    product = _create(scope)
    assert product.id is not None
    assert product.price_cents == 12990
    assert product.stock_quantity == 10
    assert product.is_active is True

    assert scope.catalog.get_product(product.id) == product
    assert scope.catalog.find_product(product.id) == product
    assert scope.catalog.find_product(999) is None


def test_missing_product_raises_not_found(scope) -> None:
    with pytest.raises(NotFoundError):
        scope.catalog.get_product(999)


def test_list_search_filter_and_pagination(scope) -> None:
    _create(scope, name="Mechanical Keyboard")
    _create(scope, name="Wireless Mouse")
    inactive = _create(scope, name="USB Cable")
    scope.catalog.update_product(inactive.id, is_active=False)

    page = scope.catalog.list_products(limit=2, offset=0)
    assert page.total == 3
    assert len(page.items) == 2

    search = scope.catalog.list_products(limit=10, offset=0, search="mouse")
    assert search.total == 1
    assert search.items[0].name == "Wireless Mouse"

    active = scope.catalog.list_products(limit=10, offset=0, is_active=True)
    assert active.total == 2

    inactive_page = scope.catalog.list_products(
        limit=10, offset=0, is_active=False
    )
    assert inactive_page.total == 1


def test_update_product_fields(scope) -> None:
    product = _create(scope)

    updated = scope.catalog.update_product(
        product.id,
        name="Quiet Keyboard",
        description=None,
        price=Decimal("99.50"),
        is_active=False,
    )

    assert updated.name == "Quiet Keyboard"
    assert updated.description is None
    assert updated.price_cents == 9950
    assert updated.is_active is False


def test_set_stock(scope) -> None:
    product = _create(scope, stock_quantity=10)
    updated = scope.catalog.set_stock(product.id, 3)
    assert updated.stock_quantity == 3


def test_reserve_and_release_stock_atomically(scope) -> None:
    product = _create(scope, stock_quantity=3)

    assert scope.catalog.reserve_stock(product.id, 2) is True
    assert scope.catalog.reserve_stock(product.id, 2) is False
    assert scope.catalog.get_product(product.id).stock_quantity == 1

    scope.catalog.release_stock(product.id, 2)
    assert scope.catalog.get_product(product.id).stock_quantity == 3


def test_inactive_product_cannot_be_reserved(scope) -> None:
    product = _create(scope, stock_quantity=5)
    scope.catalog.update_product(product.id, is_active=False)

    assert scope.catalog.reserve_stock(product.id, 1) is False


def test_invalid_stock_update_is_rejected(scope) -> None:
    product = _create(scope)
    with pytest.raises(Exception):
        scope.catalog.set_stock(product.id, -1)


def test_service_satisfies_its_contract(scope) -> None:
    from app.modules.catalog.contract import Catalog

    assert isinstance(scope.catalog, Catalog)
