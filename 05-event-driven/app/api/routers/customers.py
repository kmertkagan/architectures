"""Customer HTTP endpoints.

The router talks to the customers module through its contract. It has no idea
that a SQLAlchemy repository exists behind it.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_scope
from app.api.schemas.customer import (
    CustomerCreate,
    CustomerRead,
    CustomerUpdate,
)
from app.composition import AppScope
from app.shared.updates import UNSET

router = APIRouter(prefix="/customers", tags=["customers"])


@router.post("", response_model=CustomerRead, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    scope: AppScope = Depends(get_scope),
) -> CustomerRead:
    customer = scope.customers.create(
        name=payload.name, email=str(payload.email), phone=payload.phone
    )
    return CustomerRead.from_snapshot(customer)


@router.get("/{customer_id}", response_model=CustomerRead)
def get_customer(
    customer_id: int,
    scope: AppScope = Depends(get_scope),
) -> CustomerRead:
    return CustomerRead.from_snapshot(scope.customers.get(customer_id))


@router.patch("/{customer_id}", response_model=CustomerRead)
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    scope: AppScope = Depends(get_scope),
) -> CustomerRead:
    customer = scope.customers.update(
        customer_id,
        name=payload.name if "name" in payload.model_fields_set else UNSET,
        email=(
            str(payload.email)
            if "email" in payload.model_fields_set
            else UNSET
        ),
        phone=payload.phone if "phone" in payload.model_fields_set else UNSET,
    )
    return CustomerRead.from_snapshot(customer)
