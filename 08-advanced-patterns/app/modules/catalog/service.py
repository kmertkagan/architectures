"""Catalog module service: implementation of the ``Catalog`` contract."""

from __future__ import annotations

from decimal import Decimal

from app.modules.catalog.contract import Catalog, ProductSnapshot
from app.modules.catalog.domain import Product
from app.modules.catalog.repository import ProductRepository
from app.shared.clock import Clock
from app.shared.errors import NotFoundError
from app.shared.money import Money
from app.shared.pagination import PageResult
from app.shared.updates import UNSET, UnsetType


class ProductService(Catalog):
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

    def find_product(self, product_id: int) -> ProductSnapshot | None:
        product = self.repository.get(product_id)
        return self._snapshot(product) if product is not None else None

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
        name: str | UnsetType = UNSET,
        description: str | None | UnsetType = UNSET,
        price: Decimal | UnsetType = UNSET,
        is_active: bool | UnsetType = UNSET,
    ) -> ProductSnapshot:
        product = self.repository.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)

        now = self.clock.now()
        if not isinstance(name, UnsetType):
            product.rename(name, now)
        if not isinstance(description, UnsetType):
            product.change_description(description, now)
        if not isinstance(price, UnsetType):
            product.change_price(Money.from_amount(price), now)
        if not isinstance(is_active, UnsetType):
            product.set_active(is_active, now)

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
        return self.repository.reserve_stock(product_id, quantity)

    def release_stock(self, product_id: int, quantity: int) -> None:
        self.repository.release_stock(product_id, quantity)

    @staticmethod
    def _snapshot(product: Product) -> ProductSnapshot:
        if (
            product.id is None
            or product.created_at is None
            or product.updated_at is None
        ):  # pragma: no cover - persisted entities always have these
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
