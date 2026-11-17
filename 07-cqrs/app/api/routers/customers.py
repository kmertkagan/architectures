"""Customer HTTP endpoints.

Writes go to the command scope, reads to the query scope. The router never
chooses a database itself.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_commands, get_queries
from app.api.schemas.customer import CustomerCreate, CustomerRead, CustomerUpdate
from app.composition import CommandScope, QueryScope
from app.shared.updates import UNSET

router = APIRouter(prefix="/customers", tags=["customers"])


@router.post("", response_model=CustomerRead, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    scope: CommandScope = Depends(get_commands),
) -> CustomerRead:
    customer = scope.commands.create_customer(
        name=payload.name, email=str(payload.email), phone=payload.phone
    )
    scope.commit_and_project()
    return CustomerRead.from_view(customer)


@router.get("/{customer_id}", response_model=CustomerRead)
def get_customer(
    customer_id: int,
    scope: QueryScope = Depends(get_queries),
) -> CustomerRead:
    return CustomerRead.from_view(scope.queries.get_customer(customer_id))


@router.patch("/{customer_id}", response_model=CustomerRead)
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    scope: CommandScope = Depends(get_commands),
) -> CustomerRead:
    customer = scope.commands.update_customer(
        customer_id,
        name=payload.name if "name" in payload.model_fields_set else UNSET,
        email=str(payload.email) if "email" in payload.model_fields_set else UNSET,
        phone=payload.phone if "phone" in payload.model_fields_set else UNSET,
    )
    scope.commit_and_project()
    return CustomerRead.from_view(customer)
