"""Persistence queries for carts."""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.cart import Cart, CartItem


class CartRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_customer(self, customer_id: int) -> Cart | None:
        # selectinload avoids the N+1 queries that lazy loading would cause
        # when serializing every item's product.
        statement = (
            select(Cart)
            .options(selectinload(Cart.items).selectinload(CartItem.product))
            .where(Cart.customer_id == customer_id)
            .execution_options(populate_existing=True)
        )
        return self.db.scalar(statement)

    def clear(self, cart: Cart) -> None:
        """Remove every row through the delete-orphan cascade."""
        cart.items.clear()
