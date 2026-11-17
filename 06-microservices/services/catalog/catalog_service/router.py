"""Catalog endpoints: public products plus internal stock operations."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from catalog_service.clock import Clock
from catalog_service.repository import ProductRepository
from catalog_service.schemas import (
    Page,
    ProductCreate,
    ProductRead,
    ProductUpdate,
    StockReservation,
    StockReservationResult,
    StockUpdate,
)
from catalog_service.service import ProductService

public_router = APIRouter(prefix="/api/v1/products", tags=["products"])
internal_router = APIRouter(prefix="/internal/products", tags=["internal"])


def get_session(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_clock(request: Request) -> Clock:
    return request.app.state.clock


def get_service(
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> ProductService:
    return ProductService(ProductRepository(session), clock)


@public_router.post(
    "", response_model=ProductRead, status_code=status.HTTP_201_CREATED
)
def create_product(
    payload: ProductCreate,
    service: ProductService = Depends(get_service),
) -> ProductRead:
    product = service.create_product(
        name=payload.name,
        description=payload.description,
        price=payload.price,
        stock_quantity=payload.stock_quantity,
    )
    return ProductRead.from_snapshot(product)


@public_router.get("", response_model=Page[ProductRead])
def list_products(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    is_active: bool | None = Query(default=None),
    service: ProductService = Depends(get_service),
) -> Page[ProductRead]:
    result = service.list_products(
        limit=limit, offset=offset, search=search, is_active=is_active
    )
    return Page[ProductRead](
        items=[ProductRead.from_snapshot(product) for product in result.items],
        total=result.total,
        limit=limit,
        offset=offset,
    )


@public_router.get("/{product_id}", response_model=ProductRead)
def get_product(
    product_id: int,
    service: ProductService = Depends(get_service),
) -> ProductRead:
    return ProductRead.from_snapshot(service.get_product(product_id))


@public_router.patch("/{product_id}", response_model=ProductRead)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    service: ProductService = Depends(get_service),
) -> ProductRead:
    product = service.update_product(
        product_id,
        name=payload.name,
        description=payload.description,
        price=payload.price,
        is_active=payload.is_active,
        set_name="name" in payload.model_fields_set,
        set_description="description" in payload.model_fields_set,
        set_price="price" in payload.model_fields_set,
        set_is_active="is_active" in payload.model_fields_set,
    )
    return ProductRead.from_snapshot(product)


@public_router.patch("/{product_id}/stock", response_model=ProductRead)
def set_product_stock(
    product_id: int,
    payload: StockUpdate,
    service: ProductService = Depends(get_service),
) -> ProductRead:
    return ProductRead.from_snapshot(
        service.set_stock(product_id, payload.stock_quantity)
    )


@internal_router.post(
    "/{product_id}/reserve", response_model=StockReservationResult
)
def reserve_stock(
    product_id: int,
    payload: StockReservation,
    service: ProductService = Depends(get_service),
) -> StockReservationResult:
    """Atomic reservation used by the ordering service.

    ``reserved=false`` is a normal answer, not an error: the caller lost the
    race and must decide how to compensate. A missing product is still a 404.
    """
    return StockReservationResult(
        reserved=service.reserve_stock(product_id, payload.quantity)
    )


@internal_router.post("/{product_id}/release", status_code=status.HTTP_204_NO_CONTENT)
def release_stock(
    product_id: int,
    payload: StockReservation,
    service: ProductService = Depends(get_service),
) -> Response:
    service.release_stock(product_id, payload.quantity)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
