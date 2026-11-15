"""Inventory-level tests for the atomic stock operations."""

from decimal import Decimal

from app.repositories.product_repository import ProductRepository
from app.schemas.product import ProductCreate


def test_conditional_decrement_prevents_two_winners(
    db, product_service
) -> None:
    product = product_service.create(
        ProductCreate(
            name="Last One",
            price=Decimal("10.00"),
            stock_quantity=3,
        )
    )
    repository = ProductRepository(db)

    assert repository.try_decrement_stock(product.id, 2) is True
    assert repository.try_decrement_stock(product.id, 2) is False
    assert product_service.get(product.id).stock_quantity == 1


def test_inactive_products_cannot_be_reserved(db, product_service) -> None:
    product = product_service.create(
        ProductCreate(
            name="Retired",
            price=Decimal("10.00"),
            stock_quantity=5,
        )
    )
    product.is_active = False
    db.commit()

    assert ProductRepository(db).try_decrement_stock(product.id, 1) is False
    assert product_service.get(product.id).stock_quantity == 5


def test_stock_can_be_restored(db, product_service) -> None:
    product = product_service.create(
        ProductCreate(
            name="Returned",
            price=Decimal("10.00"),
            stock_quantity=2,
        )
    )
    repository = ProductRepository(db)

    repository.increment_stock(product.id, 3)

    assert product_service.get(product.id).stock_quantity == 5
