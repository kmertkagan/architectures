"""Product HTTP endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status

from app.application.commands import ListProducts
from app.application.use_cases.products import (
    CreateProductUseCase,
    GetProductUseCase,
    ListProductsUseCase,
    SetStockUseCase,
    UpdateProductUseCase,
)
from app.presentation.api.deps import (
    get_create_product_use_case,
    get_get_product_use_case,
    get_list_products_use_case,
    get_set_stock_use_case,
    get_update_product_use_case,
)
from app.presentation.api.schemas.common import Page
from app.presentation.api.schemas.product import (
    ProductCreate,
    ProductRead,
    ProductUpdate,
    StockUpdate,
)

router = APIRouter(prefix="/products", tags=["products"])


@router.post("", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    use_case: CreateProductUseCase = Depends(get_create_product_use_case),
) -> ProductRead:
    return ProductRead.from_entity(use_case.execute(payload.to_command()))


@router.get("", response_model=Page[ProductRead])
def list_products(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    is_active: bool | None = Query(default=None),
    use_case: ListProductsUseCase = Depends(get_list_products_use_case),
) -> Page[ProductRead]:
    result = use_case.execute(
        ListProducts(
            limit=limit,
            offset=offset,
            search=search,
            is_active=is_active,
        )
    )
    return Page[ProductRead](
        items=[ProductRead.from_entity(product) for product in result.items],
        total=result.total,
        limit=limit,
        offset=offset,
    )


@router.get("/{product_id}", response_model=ProductRead)
def get_product(
    product_id: int,
    use_case: GetProductUseCase = Depends(get_get_product_use_case),
) -> ProductRead:
    return ProductRead.from_entity(use_case.execute(product_id))


@router.patch("/{product_id}", response_model=ProductRead)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    use_case: UpdateProductUseCase = Depends(get_update_product_use_case),
) -> ProductRead:
    command = payload.to_command(product_id)
    return ProductRead.from_entity(use_case.execute(command))


@router.patch("/{product_id}/stock", response_model=ProductRead)
def set_product_stock(
    product_id: int,
    payload: StockUpdate,
    use_case: SetStockUseCase = Depends(get_set_stock_use_case),
) -> ProductRead:
    return ProductRead.from_entity(use_case.execute(payload.to_command(product_id)))
