"""Product use cases."""

from sqlalchemy.orm import Session

from app.models.product import Product
from app.money import to_cents
from app.repositories.product_repository import ProductRepository
from app.schemas.product import ProductCreate, ProductUpdate, StockUpdate
from app.services.exceptions import NotFoundError


class ProductService:
    def __init__(self, db: Session, products: ProductRepository) -> None:
        self.db = db
        self.products = products

    def create(self, payload: ProductCreate) -> Product:
        product = Product(
            name=payload.name,
            description=payload.description or None,
            price_cents=to_cents(payload.price),
            stock_quantity=payload.stock_quantity,
        )
        self.products.add(product)
        self.db.commit()
        return product

    def list(
        self,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> tuple[list[Product], int]:
        return self.products.list(
            limit=limit, offset=offset, search=search, is_active=is_active
        )

    def get(self, product_id: int) -> Product:
        product = self.products.get(product_id)
        if product is None:
            raise NotFoundError.for_resource("product", product_id)
        return product

    def update(self, product_id: int, payload: ProductUpdate) -> Product:
        product = self.get(product_id)
        changes = payload.model_dump(exclude_unset=True)

        if "price" in changes:
            changes["price_cents"] = to_cents(changes.pop("price"))
        if "description" in changes:
            changes["description"] = changes["description"] or None

        for field, value in changes.items():
            setattr(product, field, value)

        self.db.commit()
        return product

    def set_stock(self, product_id: int, payload: StockUpdate) -> Product:
        product = self.get(product_id)
        product.stock_quantity = payload.stock_quantity
        self.db.commit()
        return product
