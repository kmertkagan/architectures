"""Catalog repository, including atomic stock operations."""

from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from catalog_service.domain import Product
from catalog_service.models import ProductModel
from catalog_service.values import Money, PageResult


def to_product(row: ProductModel) -> Product:
    return Product(
        id=row.id,
        name=row.name,
        description=row.description,
        price=Money.from_cents(row.price_cents),
        stock_quantity=row.stock_quantity,
        is_active=row.is_active,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class ProductRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, product_id: int) -> Product | None:
        row = self.session.get(ProductModel, product_id)
        return to_product(row) if row is not None else None

    def list(
        self,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> PageResult[Product]:
        filters = []
        if search:
            filters.append(ProductModel.name.ilike(f"%{search}%"))
        if is_active is not None:
            filters.append(ProductModel.is_active.is_(is_active))

        base = select(ProductModel).where(*filters)
        total = self.session.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        rows = list(
            self.session.scalars(
                base.order_by(ProductModel.id).limit(limit).offset(offset)
            )
        )
        return PageResult(items=[to_product(row) for row in rows], total=int(total))

    def add(self, product: Product) -> None:
        row = ProductModel(
            name=product.name,
            description=product.description,
            price_cents=product.price.cents,
            stock_quantity=product.stock_quantity,
            is_active=product.is_active,
            created_at=product.created_at,
            updated_at=product.updated_at,
        )
        self.session.add(row)
        self.session.flush()
        product.id = row.id

    def save(self, product: Product) -> None:
        row = self.session.get(ProductModel, product.id)
        if row is None:  # pragma: no cover
            raise LookupError(f"Product {product.id} is not persisted")
        row.name = product.name
        row.description = product.description
        row.price_cents = product.price.cents
        row.stock_quantity = product.stock_quantity
        row.is_active = product.is_active
        row.updated_at = product.updated_at
        self.session.flush()

    def reserve_stock(self, product_id: int, quantity: int) -> bool:
        """Atomic conditional decrement.

        The database decides the race. The ordering service may have read a
        higher stock a moment earlier; only this UPDATE is authoritative.
        """
        statement = (
            update(ProductModel)
            .where(
                ProductModel.id == product_id,
                ProductModel.is_active.is_(True),
                ProductModel.stock_quantity >= quantity,
            )
            .values(stock_quantity=ProductModel.stock_quantity - quantity)
            .execution_options(synchronize_session="fetch")
        )
        result = self.session.execute(statement)
        return result.rowcount == 1

    def release_stock(self, product_id: int, quantity: int) -> None:
        statement = (
            update(ProductModel)
            .where(ProductModel.id == product_id)
            .values(stock_quantity=ProductModel.stock_quantity + quantity)
            .execution_options(synchronize_session="fetch")
        )
        self.session.execute(statement)
