"""Product entity, including the rules that protect its invariants."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.shared.errors import ValidationError
from app.shared.money import Money


@dataclass(slots=True)
class Product:
    id: int | None
    name: str
    description: str | None
    price: Money
    stock_quantity: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if len(self.name.strip()) < 2:
            raise ValidationError(
                "Product name must contain at least two characters",
                details={"field": "name"},
            )
        if self.price.cents <= 0:
            raise ValidationError(
                "Product price must be positive", details={"field": "price"}
            )
        if self.stock_quantity < 0:
            raise ValidationError(
                "Stock cannot be negative", details={"field": "stock_quantity"}
            )

    @classmethod
    def create(
        cls,
        *,
        name: str,
        description: str | None,
        price: Money,
        stock_quantity: int,
        now: datetime,
    ) -> "Product":
        return cls(
            id=None,
            name=name.strip(),
            description=description or None,
            price=price,
            stock_quantity=stock_quantity,
            is_active=True,
            created_at=now,
            updated_at=now,
        )

    def rename(self, name: str, now: datetime) -> None:
        if len(name.strip()) < 2:
            raise ValidationError(
                "Product name must contain at least two characters",
                details={"field": "name"},
            )
        self.name = name.strip()
        self.touch(now)

    def change_description(self, description: str | None, now: datetime) -> None:
        self.description = description or None
        self.touch(now)

    def change_price(self, price: Money, now: datetime) -> None:
        if price.cents <= 0:
            raise ValidationError(
                "Product price must be positive", details={"field": "price"}
            )
        self.price = price
        self.touch(now)

    def set_active(self, is_active: bool, now: datetime) -> None:
        self.is_active = is_active
        self.touch(now)

    def set_stock(self, stock_quantity: int, now: datetime) -> None:
        if stock_quantity < 0:
            raise ValidationError(
                "Stock cannot be negative", details={"field": "stock_quantity"}
            )
        self.stock_quantity = stock_quantity
        self.touch(now)

    def can_fulfil(self, quantity: int) -> bool:
        return self.is_active and self.stock_quantity >= quantity

    def touch(self, now: datetime) -> None:
        self.updated_at = now
