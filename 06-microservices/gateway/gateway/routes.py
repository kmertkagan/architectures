"""The public HTTP contract, unchanged across every phase of the lab.

Nineteen operations. Nothing else. The gateway validates the input, forwards to
the owning service and returns the upstream status and body unchanged. The paths
are identical to Phases 1-5, so the same client works against every
implementation.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse

from gateway.handlers import forward
from gateway.schemas import (
    CartItemAdd,
    CartItemUpdate,
    CustomerCreate,
    CustomerUpdate,
    ErrorResponse,
    OrderCreate,
    OrderStatusUpdate,
    ProductCreate,
    ProductUpdate,
    StockUpdate,
    body,
)
from gateway.upstream import GatewayClient, UpstreamResponse

router = APIRouter()

ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Resource not found"},
    409: {"model": ErrorResponse, "description": "Conflict"},
    422: {"model": ErrorResponse, "description": "Validation failed"},
    502: {"model": ErrorResponse, "description": "A service is unavailable"},
}
JSON = dict[str, Any]


def get_upstream(request: Request) -> GatewayClient:
    return request.app.state.upstream


def _forward(response: UpstreamResponse) -> JSONResponse:
    return forward(response)


def _params(**values: Any) -> dict[str, Any]:
    """Drop unset query parameters instead of sending ``null`` upstream."""
    return {key: value for key, value in values.items() if value is not None}


# ---------------------------------------------------------------------------
# Customers (customers service)
# ---------------------------------------------------------------------------


@router.post(
    "/api/v1/customers",
    response_model=JSON,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORS,
    tags=["customers"],
)
def create_customer(
    payload: CustomerCreate,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "customers", "POST", "/api/v1/customers", json=body(payload)
        )
    )


@router.get(
    "/api/v1/customers/{customer_id}",
    response_model=JSON,
    responses=ERRORS,
    tags=["customers"],
)
def get_customer(
    customer_id: int,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request("customers", "GET", f"/api/v1/customers/{customer_id}")
    )


@router.patch(
    "/api/v1/customers/{customer_id}",
    response_model=JSON,
    responses=ERRORS,
    tags=["customers"],
)
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "customers",
            "PATCH",
            f"/api/v1/customers/{customer_id}",
            json=body(payload),
        )
    )


# ---------------------------------------------------------------------------
# Products (catalog service)
# ---------------------------------------------------------------------------


@router.post(
    "/api/v1/products",
    response_model=JSON,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORS,
    tags=["products"],
)
def create_product(
    payload: ProductCreate,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "catalog", "POST", "/api/v1/products", json=body(payload)
        )
    )


@router.get(
    "/api/v1/products",
    response_model=JSON,
    responses=ERRORS,
    tags=["products"],
)
def list_products(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    is_active: bool | None = Query(default=None),
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "catalog",
            "GET",
            "/api/v1/products",
            params=_params(
                limit=limit,
                offset=offset,
                search=search,
                is_active=is_active,
            ),
        )
    )


@router.get(
    "/api/v1/products/{product_id}",
    response_model=JSON,
    responses=ERRORS,
    tags=["products"],
)
def get_product(
    product_id: int,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request("catalog", "GET", f"/api/v1/products/{product_id}")
    )


@router.patch(
    "/api/v1/products/{product_id}",
    response_model=JSON,
    responses=ERRORS,
    tags=["products"],
)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "catalog",
            "PATCH",
            f"/api/v1/products/{product_id}",
            json=body(payload),
        )
    )


@router.patch(
    "/api/v1/products/{product_id}/stock",
    response_model=JSON,
    responses=ERRORS,
    tags=["products"],
)
def set_product_stock(
    product_id: int,
    payload: StockUpdate,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "catalog",
            "PATCH",
            f"/api/v1/products/{product_id}/stock",
            json=body(payload),
        )
    )


# ---------------------------------------------------------------------------
# Cart (ordering service)
# ---------------------------------------------------------------------------


@router.get(
    "/api/v1/customers/{customer_id}/cart",
    response_model=JSON,
    responses=ERRORS,
    tags=["cart"],
)
def get_cart(
    customer_id: int,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "ordering", "GET", f"/api/v1/customers/{customer_id}/cart"
        )
    )


@router.post(
    "/api/v1/customers/{customer_id}/cart/items",
    response_model=JSON,
    responses=ERRORS,
    tags=["cart"],
)
def add_cart_item(
    customer_id: int,
    payload: CartItemAdd,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "ordering",
            "POST",
            f"/api/v1/customers/{customer_id}/cart/items",
            json=body(payload),
        )
    )


@router.patch(
    "/api/v1/customers/{customer_id}/cart/items/{product_id}",
    response_model=JSON,
    responses=ERRORS,
    tags=["cart"],
)
def update_cart_item(
    customer_id: int,
    product_id: int,
    payload: CartItemUpdate,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "ordering",
            "PATCH",
            f"/api/v1/customers/{customer_id}/cart/items/{product_id}",
            json=body(payload),
        )
    )


@router.delete(
    "/api/v1/customers/{customer_id}/cart/items/{product_id}",
    response_model=JSON,
    responses=ERRORS,
    tags=["cart"],
)
def remove_cart_item(
    customer_id: int,
    product_id: int,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "ordering",
            "DELETE",
            f"/api/v1/customers/{customer_id}/cart/items/{product_id}",
        )
    )


# ---------------------------------------------------------------------------
# Orders (ordering service)
# ---------------------------------------------------------------------------


@router.post(
    "/api/v1/customers/{customer_id}/orders",
    response_model=JSON,
    status_code=status.HTTP_201_CREATED,
    responses={
        **ERRORS,
        402: {"model": ErrorResponse, "description": "Payment declined"},
    },
    tags=["orders"],
)
def create_order(
    customer_id: int,
    payload: OrderCreate,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "ordering",
            "POST",
            f"/api/v1/customers/{customer_id}/orders",
            json=body(payload),
        )
    )


@router.get(
    "/api/v1/customers/{customer_id}/orders",
    response_model=JSON,
    responses=ERRORS,
    tags=["orders"],
)
def list_customer_orders(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: str | None = Query(default=None, alias="status"),
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "ordering",
            "GET",
            f"/api/v1/customers/{customer_id}/orders",
            params=_params(
                limit=limit, offset=offset, status=status_filter
            ),
        )
    )


@router.get(
    "/api/v1/orders/{order_id}",
    response_model=JSON,
    responses=ERRORS,
    tags=["orders"],
)
def get_order(
    order_id: int,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request("ordering", "GET", f"/api/v1/orders/{order_id}")
    )


@router.post(
    "/api/v1/orders/{order_id}/cancel",
    response_model=JSON,
    responses=ERRORS,
    tags=["orders"],
)
def cancel_order(
    order_id: int,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "ordering", "POST", f"/api/v1/orders/{order_id}/cancel"
        )
    )


@router.patch(
    "/api/v1/orders/{order_id}/status",
    response_model=JSON,
    responses=ERRORS,
    tags=["orders"],
)
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    return _forward(
        upstream.request(
            "ordering",
            "PATCH",
            f"/api/v1/orders/{order_id}/status",
            json=body(payload),
        )
    )


# ---------------------------------------------------------------------------
# Notifications (customers check + notifications service)
# ---------------------------------------------------------------------------


@router.get(
    "/api/v1/customers/{customer_id}/notifications",
    response_model=JSON,
    responses=ERRORS,
    tags=["notifications"],
)
def list_customer_notifications(
    customer_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    upstream: GatewayClient = Depends(get_upstream),
) -> JSONResponse:
    """Preserve the public 404 for a missing customer.

    The notifications service deliberately does not know customers. The gateway
    performs the existence check first, so the composed API behaves exactly like
    the single-process phases without adding a cross-service dependency.
    """
    customer = upstream.request(
        "customers", "GET", f"/api/v1/customers/{customer_id}"
    )
    if customer.status_code != 200:
        return _forward(customer)
    return _forward(
        upstream.request(
            "notifications",
            "GET",
            f"/api/v1/customers/{customer_id}/notifications",
            params={"limit": limit, "offset": offset},
        )
    )
