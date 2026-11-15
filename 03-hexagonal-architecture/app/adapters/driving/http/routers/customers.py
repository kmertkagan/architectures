"""Customer HTTP endpoints. These functions only translate HTTP to use cases."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.core.ports.driving import (
    CreateCustomerPort,
    GetCustomerPort,
    UpdateCustomerPort,
)
from app.adapters.driving.http.deps import (
    get_create_customer_use_case,
    get_get_customer_use_case,
    get_update_customer_use_case,
)
from app.adapters.driving.http.schemas.customer import (
    CustomerCreate,
    CustomerRead,
    CustomerUpdate,
)

router = APIRouter(prefix="/customers", tags=["customers"])


@router.post("", response_model=CustomerRead, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    use_case: CreateCustomerPort = Depends(get_create_customer_use_case),
) -> CustomerRead:
    return CustomerRead.from_entity(use_case.execute(payload.to_command()))


@router.get("/{customer_id}", response_model=CustomerRead)
def get_customer(
    customer_id: int,
    use_case: GetCustomerPort = Depends(get_get_customer_use_case),
) -> CustomerRead:
    return CustomerRead.from_entity(use_case.execute(customer_id))


@router.patch("/{customer_id}", response_model=CustomerRead)
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    use_case: UpdateCustomerPort = Depends(get_update_customer_use_case),
) -> CustomerRead:
    command = payload.to_command(customer_id)
    return CustomerRead.from_entity(use_case.execute(command))
