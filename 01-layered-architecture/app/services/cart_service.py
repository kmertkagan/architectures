"""Cart use cases.

Important business decision: adding an item does NOT reserve stock. A cart is
just intent. Stock is reserved atomically during checkout, otherwise abandoned
carts would lock inventory forever.
"""

from sqlalchemy.orm import Session

from app.models.cart import Cart, CartItem
from app.models.product import Product
from app.repositories.cart_repository import CartRepository
from app.repositories.customer_repository import CustomerRepository
from app.repositories.product_repository import ProductRepository
from app.schemas.cart import CartItemAdd, CartItemUpdate
from app.services.exceptions import ConflictError, NotFoundError


class CartService:
    def __init__(
        self,
        db: Session,
        carts: CartRepository,
        products: ProductRepository,
        customers: CustomerRepository,
    ) -> None:
        self.db = db
        self.carts = carts
        self.products = products
        self.customers = customers

    def get(self, customer_id: int) -> Cart:
        self._ensure_customer(customer_id)
        cart = self.carts.get_by_customer(customer_id)
        if cart is None:
            raise NotFoundError.for_resource("cart", customer_id)
        return cart

    def add_item(self, customer_id: int, payload: CartItemAdd) -> Cart:
        cart = self.get(customer_id)
        product = self._get_product(payload.product_id)
        self._ensure_purchasable(product)

        existing = self._find_item(cart, product.id)
        new_quantity = payload.quantity + (existing.quantity if existing else 0)
        self._ensure_stock(product, new_quantity)

        if existing is not None:
            existing.quantity = new_quantity
        else:
            cart.items.append(CartItem(product=product, quantity=payload.quantity))

        self.db.commit()
        return self._reload(customer_id)

    def update_item(
        self, customer_id: int, product_id: int, payload: CartItemUpdate
    ) -> Cart:
        cart = self.get(customer_id)
        item = self._find_item(cart, product_id)
        if item is None:
            raise NotFoundError.for_resource("cart item", product_id)

        product = self._get_product(product_id)
        self._ensure_purchasable(product)
        self._ensure_stock(product, payload.quantity)

        item.quantity = payload.quantity
        self.db.commit()
        return self._reload(customer_id)

    def remove_item(self, customer_id: int, product_id: int) -> Cart:
        cart = self.get(customer_id)
        item = self._find_item(cart, product_id)
        if item is None:
            raise NotFoundError.for_resource("cart item", product_id)

        cart.items.remove(item)
        self.db.commit()
        return self._reload(customer_id)

    def _reload(self, customer_id: int) -> Cart:
        cart = self.carts.get_by_customer(customer_id)
        if cart is None:
            raise NotFoundError.for_resource("cart", customer_id)
        return cart

    def _ensure_customer(self, customer_id: int) -> None:
        if self.customers.get(customer_id) is None:
            raise NotFoundError.for_resource("customer", customer_id)

    def _get_product(self, product_id: int) -> Product:
        product = self.products.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        return product

    @staticmethod
    def _ensure_purchasable(product: Product) -> None:
        if not product.is_active:
            raise ConflictError(
                "Product is not available for purchase",
                details={"reason": "product_unavailable", "product_id": product.id},
            )

    @staticmethod
    def _ensure_stock(product: Product, requested: int) -> None:
        if requested > product.stock_quantity:
            raise ConflictError(
                f"Only {product.stock_quantity} unit(s) of '{product.name}' are available",
                details={
                    "reason": "insufficient_stock",
                    "product_id": product.id,
                    "requested": requested,
                    "available": product.stock_quantity,
                },
            )

    @staticmethod
    def _find_item(cart: Cart, product_id: int) -> CartItem | None:
        return next((item for item in cart.items if item.product_id == product_id), None)
