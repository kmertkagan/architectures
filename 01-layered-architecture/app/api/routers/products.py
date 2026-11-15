"""Product HTTP endpoints."""

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_product_service
from app.models.product import Product
from app.schemas.common import Page
from app.schemas.product import (
    ProductCreate,
    ProductRead,
    ProductUpdate,
    StockUpdate,
)
from app.services.product_service import ProductService

router = APIRouter(prefix="/products", tags=["products"])


@router.post("", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    service: ProductService = Depends(get_product_service),
) -> Product:
    return service.create(payload)


@router.get("", response_model=Page[ProductRead])
def list_products(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    is_active: bool | None = Query(default=None),
    service: ProductService = Depends(get_product_service),
) -> Page[ProductRead]:
    products, total = service.list(
        limit=limit, offset=offset, search=search, is_active=is_active
    )
    return Page[ProductRead](
        items=[ProductRead.model_validate(product) for product in products],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{product_id}", response_model=ProductRead)
def get_product(
    product_id: int,
    service: ProductService = Depends(get_product_service),
) -> Product:
    return service.get(product_id)


@router.patch("/{product_id}", response_model=ProductRead)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    service: ProductService = Depends(get_product_service),
) -> Product:
    return service.update(product_id, payload)


@router.patch("/{product_id}/stock", response_model=ProductRead)
def set_product_stock(
    product_id: int,
    payload: StockUpdate,
    service: ProductService = Depends(get_product_service),
) -> Product:
    return service.set_stock(product_id, payload)
