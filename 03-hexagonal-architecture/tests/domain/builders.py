"""Small entity builders shared by domain tests."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from app.core.domain.entities.customer import Customer
from app.core.domain.entities.product import Product
from app.core.domain.value_objects import Email, Money

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_product(
    *,
    product_id: int = 1,
    name: str = "Widget",
    price: str = "10.00",
    stock: int = 5,
    is_active: bool = True,
) -> Product:
    return Product(
        id=product_id,
        name=name,
        description=None,
        price=Money.from_amount(Decimal(price)),
        stock_quantity=stock,
        is_active=is_active,
        created_at=NOW,
        updated_at=NOW,
    )


def make_customer(
    *, customer_id: int = 1, email: str = "buyer@example.com"
) -> Customer:
    return Customer(
        id=customer_id,
        name="Buyer",
        email=Email(email),
        phone=None,
        created_at=NOW,
        updated_at=NOW,
    )
