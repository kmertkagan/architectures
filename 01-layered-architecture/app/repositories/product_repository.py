"""Persistence queries for products, including the atomic stock operations."""

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.product import Product


class ProductRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, product_id: int) -> Product | None:
        return self.db.get(Product, product_id)

    def list(
        self,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> tuple[list[Product], int]:
        filters = []
        if search:
            filters.append(Product.name.ilike(f"%{search}%"))
        if is_active is not None:
            filters.append(Product.is_active.is_(is_active))

        base = select(Product).where(*filters)
        total = self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        items = list(
            self.db.scalars(base.order_by(Product.id).limit(limit).offset(offset))
        )
        return items, int(total)

    def add(self, product: Product) -> None:
        self.db.add(product)

    def try_decrement_stock(self, product_id: int, quantity: int) -> bool:
        """Atomically reserve stock.

        A plain "read stock, then subtract" is a race: two checkouts can read
        the same value and both succeed. The WHERE clause makes the database
        the arbiter. rowcount == 0 means somebody else took the stock first.
        """
        statement = (
            update(Product)
            .where(
                Product.id == product_id,
                Product.is_active.is_(True),
                Product.stock_quantity >= quantity,
            )
            .values(stock_quantity=Product.stock_quantity - quantity)
            .execution_options(synchronize_session="fetch")
        )
        result = self.db.execute(statement)
        return result.rowcount == 1

    def increment_stock(self, product_id: int, quantity: int) -> None:
        """Return stock after a failed payment or a cancellation."""
        statement = (
            update(Product)
            .where(Product.id == product_id)
            .values(stock_quantity=Product.stock_quantity + quantity)
            .execution_options(synchronize_session="fetch")
        )
        self.db.execute(statement)
