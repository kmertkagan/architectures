"""Cart entity.

Important business decision: adding an item does NOT reserve stock. A cart is
just intent. Stock is reserved atomically during checkout, otherwise abandoned
carts would lock inventory forever.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.core.domain.entities.product import Product
from app.core.domain.exceptions import BusinessRuleViolation
from app.core.domain.value_objects import Money


@dataclass(slots=True)
class CartItem:
    product: Product
    quantity: int

    @property
    def product_id(self) -> int | None:
        return self.product.id

    @property
    def product_name(self) -> str:
        return self.product.name

    @property
    def unit_price(self) -> Money:
        return self.product.price

    @property
    def line_total(self) -> Money:
        return self.product.price.multiply(self.quantity)


@dataclass(slots=True)
class Cart:
    id: int | None
    customer_id: int
    items: list[CartItem] = field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def total(self) -> Money:
        # Cart totals are derived from current product prices; no total is
        # stored on the cart because it would go stale immediately.
        return sum((item.line_total for item in self.items), Money.zero())

    def find_item(self, product_id: int) -> CartItem | None:
        return next(
            (item for item in self.items if item.product_id == product_id), None
        )

    def add_product(
        self, product: Product, quantity: int, now: datetime
    ) -> None:
        if not product.is_active:
            raise BusinessRuleViolation(
                "Product is not available for purchase",
                details={"reason": "product_unavailable", "product_id": product.id},
            )

        existing = self.find_item(product.id)
        new_quantity = quantity + (existing.quantity if existing else 0)
        self._ensure_stock(product, new_quantity)

        if existing is not None:
            existing.quantity = new_quantity
        else:
            self.items.append(CartItem(product=product, quantity=quantity))
        self.touch(now)

    def change_quantity(
        self, product: Product, quantity: int, now: datetime
    ) -> None:
        if not product.is_active:
            raise BusinessRuleViolation(
                "Product is not available for purchase",
                details={"reason": "product_unavailable", "product_id": product.id},
            )
        self._ensure_stock(product, quantity)

        item = self.find_item(product.id)
        if item is None:
            raise BusinessRuleViolation(
                "Cart item is not present",
                details={"reason": "missing_cart_item", "product_id": product.id},
            )
        item.quantity = quantity
        self.touch(now)

    def remove_product(self, product_id: int, now: datetime) -> None:
        self.items = [item for item in self.items if item.product_id != product_id]
        self.touch(now)

    def clear(self, now: datetime) -> None:
        self.items.clear()
        self.touch(now)

    def touch(self, now: datetime) -> None:
        self.updated_at = now

    @staticmethod
    def _ensure_stock(product: Product, requested: int) -> None:
        if requested > product.stock_quantity:
            raise BusinessRuleViolation(
                f"Only {product.stock_quantity} unit(s) of "
                f"'{product.name}' are available",
                details={
                    "reason": "insufficient_stock",
                    "product_id": product.id,
                    "requested": requested,
                    "available": product.stock_quantity,
                },
            )
