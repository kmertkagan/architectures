"""Product HTTP endpoints backed by the catalog contract."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import get_scope
from app.api.schemas.common import Page
from app.api.schemas.product import (
    ProductCreate,
    ProductRead,
    ProductUpdate,
    StockUpdate,
)
from app.composition import AppScope
from app.shared.updates import UNSET

router = APIRouter(prefix="/products", tags=["products"])


@router.post("", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    scope: AppScope = Depends(get_scope),
) -> ProductRead:
    product = scope.catalog.create_product(
        name=payload.name,
        description=payload.description,
        price=payload.price,
        stock_quantity=payload.stock_quantity,
    )
    return ProductRead.from_snapshot(product)


@router.get("", response_model=Page[ProductRead])
def list_products(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    is_active: bool | None = Query(default=None),
    scope: AppScope = Depends(get_scope),
) -> Page[ProductRead]:
    result = scope.catalog.list_products(
        limit=limit, offset=offset, search=search, is_active=is_active
    )
    return Page[ProductRead](
        items=[ProductRead.from_snapshot(product) for product in result.items],
        total=result.total,
        limit=limit,
        offset=offset,
    )


@router.get("/{product_id}", response_model=ProductRead)
def get_product(
    product_id: int,
    scope: AppScope = Depends(get_scope),
) -> ProductRead:
    return ProductRead.from_snapshot(scope.catalog.get_product(product_id))


@router.patch("/{product_id}", response_model=ProductRead)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    scope: AppScope = Depends(get_scope),
) -> ProductRead:
    product = scope.catalog.update_product(
        product_id,
        name=payload.name if "name" in payload.model_fields_set else UNSET,
        description=(
            payload.description
            if "description" in payload.model_fields_set
            else UNSET
        ),
        price=payload.price if "price" in payload.model_fields_set else UNSET,
        is_active=(
            payload.is_active if "is_active" in payload.model_fields_set else UNSET
        ),
    )
    return ProductRead.from_snapshot(product)


@router.patch("/{product_id}/stock", response_model=ProductRead)
def set_product_stock(
    product_id: int,
    payload: StockUpdate,
    scope: AppScope = Depends(get_scope),
) -> ProductRead:
    product = scope.catalog.set_stock(product_id, payload.stock_quantity)
    return ProductRead.from_snapshot(product)
