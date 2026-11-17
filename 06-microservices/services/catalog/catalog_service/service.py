"""Catalog application service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from catalog_service.clock import Clock
from catalog_service.domain import Product
from catalog_service.errors import NotFoundError
from catalog_service.repository import ProductRepository
from catalog_service.values import Money, PageResult


@dataclass(frozen=True, slots=True)
class ProductSnapshot:
    id: int
    name: str
    description: str | None
    price_cents: int
    stock_quantity: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProductService:
    def __init__(self, repository: ProductRepository, clock: Clock) -> None:
        self.repository = repository
        self.clock = clock

    def create_product(
        self,
        *,
        name: str,
        description: str | None,
        price: Decimal,
        stock_quantity: int,
    ) -> ProductSnapshot:
        product = Product.create(
            name=name,
            description=description,
            price=Money.from_amount(price),
            stock_quantity=stock_quantity,
            now=self.clock.now(),
        )
        self.repository.add(product)
        return self._snapshot(product)

    def get_product(self, product_id: int) -> ProductSnapshot:
        product = self.repository.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        return self._snapshot(product)

    def list_products(
        self,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> PageResult[ProductSnapshot]:
        page = self.repository.list(
            limit=limit, offset=offset, search=search, is_active=is_active
        )
        return PageResult(
            items=[self._snapshot(product) for product in page.items],
            total=page.total,
        )

    def update_product(
        self,
        product_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        price: Decimal | None = None,
        is_active: bool | None = None,
        set_name: bool = False,
        set_description: bool = False,
        set_price: bool = False,
        set_is_active: bool = False,
    ) -> ProductSnapshot:
        product = self.repository.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)

        now = self.clock.now()
        if set_name:
            product.rename(name or "", now)
        if set_description:
            product.change_description(description, now)
        if set_price:
            product.change_price(Money.from_amount(price or Decimal("0")), now)
        if set_is_active:
            product.set_active(bool(is_active), now)
        self.repository.save(product)
        return self._snapshot(product)

    def set_stock(self, product_id: int, stock_quantity: int) -> ProductSnapshot:
        product = self.repository.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        product.set_stock(stock_quantity, self.clock.now())
        self.repository.save(product)
        return self._snapshot(product)

    def reserve_stock(self, product_id: int, quantity: int) -> bool:
        product = self.repository.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        return self.repository.reserve_stock(product_id, quantity)

    def release_stock(self, product_id: int, quantity: int) -> None:
        product = self.repository.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        self.repository.release_stock(product_id, quantity)

    @staticmethod
    def _snapshot(product: Product) -> ProductSnapshot:
        if product.id is None:  # pragma: no cover
            raise ValueError("Cannot snapshot an unsaved product")
        return ProductSnapshot(
            id=product.id,
            name=product.name,
            description=product.description,
            price_cents=product.price.cents,
            stock_quantity=product.stock_quantity,
            is_active=product.is_active,
            created_at=product.created_at,
            updated_at=product.updated_at,
        )
