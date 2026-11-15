"""Product use cases."""

from __future__ import annotations

from app.core.application.commands import (
    CreateProduct,
    ListProducts,
    SetStock,
    UpdateProduct,
    UNSET,
)
from app.core.application.common import PageResult
from app.core.application.exceptions import NotFoundError
from app.core.application.use_cases.base import UseCase
from app.core.domain.entities.product import Product
from app.core.domain.value_objects import Money


class CreateProductUseCase(UseCase):
    def execute(self, command: CreateProduct) -> Product:
        now = self.clock.now()
        product = Product(
            id=None,
            name=command.name.strip(),
            description=command.description or None,
            price=Money.from_amount(command.price),
            stock_quantity=command.stock_quantity,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self.uow.products.add(product)
        assert product.id is not None
        self.uow.commit()
        return self._reload(product.id)

    def _reload(self, product_id: int) -> Product:
        product = self.uow.products.get(product_id)
        if product is None:  # pragma: no cover - defensive
            raise NotFoundError.for_resource("product", product_id)
        return product


class ListProductsUseCase(UseCase):
    def execute(self, command: ListProducts) -> PageResult[Product]:
        return self.uow.products.list(
            limit=command.limit,
            offset=command.offset,
            search=command.search,
            is_active=command.is_active,
        )


class GetProductUseCase(UseCase):
    def execute(self, product_id: int) -> Product:
        product = self.uow.products.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        return product


class UpdateProductUseCase(UseCase):
    def execute(self, command: UpdateProduct) -> Product:
        product = self.uow.products.get(command.product_id)
        if product is None:
            raise NotFoundError.for_resource("product", command.product_id)

        now = self.clock.now()

        if command.name is not UNSET:
            product.rename(str(command.name), now)
        if command.description is not UNSET:
            product.change_description(
                command.description
                if isinstance(command.description, str)
                else None,
                now,
            )
        if command.price is not UNSET:
            product.change_price(Money.from_amount(command.price), now)
        if command.is_active is not UNSET:
            product.set_active(bool(command.is_active), now)

        self.uow.products.save(product)
        self.uow.commit()
        return self._reload(command.product_id)

    def _reload(self, product_id: int) -> Product:
        product = self.uow.products.get(product_id)
        if product is None:  # pragma: no cover - defensive
            raise NotFoundError.for_resource("product", product_id)
        return product


class SetStockUseCase(UseCase):
    def execute(self, command: SetStock) -> Product:
        product = self.uow.products.get(command.product_id)
        if product is None:
            raise NotFoundError.for_resource("product", command.product_id)

        product.set_stock(command.stock_quantity, self.clock.now())
        self.uow.products.save(product)
        self.uow.commit()
        return self._reload(command.product_id)

    def _reload(self, product_id: int) -> Product:
        product = self.uow.products.get(product_id)
        if product is None:  # pragma: no cover - defensive
            raise NotFoundError.for_resource("product", product_id)
        return product
