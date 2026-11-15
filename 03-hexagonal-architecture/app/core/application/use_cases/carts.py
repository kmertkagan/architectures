"""Cart use cases.

The cart belongs to a customer, and every customer is created with one. The
domain Cart enforces availability and stock boundaries; the use case only
orchestrates loading, saving and reloading.
"""

from __future__ import annotations

from app.core.application.commands import AddCartItem, RemoveCartItem, UpdateCartItem
from app.core.application.exceptions import NotFoundError
from app.core.application.use_cases.base import UseCase
from app.core.domain.entities.cart import Cart
from app.core.domain.entities.product import Product


class _CartUseCase(UseCase):
    def _cart(self, customer_id: int) -> Cart:
        if self.uow.customers.get(customer_id) is None:
            raise NotFoundError.for_resource("customer", customer_id)
        cart = self.uow.carts.get_by_customer(customer_id)
        if cart is None:
            raise NotFoundError.for_resource("cart", customer_id)
        return cart

    def _product(self, product_id: int) -> Product:
        product = self.uow.products.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        return product

    def _reload(self, customer_id: int) -> Cart:
        cart = self.uow.carts.get_by_customer(customer_id)
        if cart is None:  # pragma: no cover - defensive
            raise NotFoundError.for_resource("cart", customer_id)
        return cart


class GetCartUseCase(_CartUseCase):
    def execute(self, customer_id: int) -> Cart:
        return self._cart(customer_id)


class AddCartItemUseCase(_CartUseCase):
    def execute(self, command: AddCartItem) -> Cart:
        cart = self._cart(command.customer_id)
        product = self._product(command.product_id)

        cart.add_product(product, command.quantity, self.clock.now())
        self.uow.carts.save(cart)
        self.uow.commit()
        return self._reload(command.customer_id)


class UpdateCartItemUseCase(_CartUseCase):
    def execute(self, command: UpdateCartItem) -> Cart:
        cart = self._cart(command.customer_id)
        if cart.find_item(command.product_id) is None:
            raise NotFoundError.for_resource("cart item", command.product_id)

        product = self._product(command.product_id)
        cart.change_quantity(product, command.quantity, self.clock.now())
        self.uow.carts.save(cart)
        self.uow.commit()
        return self._reload(command.customer_id)


class RemoveCartItemUseCase(_CartUseCase):
    def execute(self, command: RemoveCartItem) -> Cart:
        cart = self._cart(command.customer_id)
        if cart.find_item(command.product_id) is None:
            raise NotFoundError.for_resource("cart item", command.product_id)

        cart.remove_product(command.product_id, self.clock.now())
        self.uow.carts.save(cart)
        self.uow.commit()
        return self._reload(command.customer_id)
