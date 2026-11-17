"""Customer HTTP endpoints."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from customer_service.clock import Clock
from customer_service.repository import CustomerRepository
from customer_service.schemas import (
    CustomerCreate,
    CustomerRead,
    CustomerUpdate,
)
from customer_service.service import CustomerService

router = APIRouter(prefix="/api/v1/customers", tags=["customers"])


def get_session(request: Request) -> Iterator[Session]:
    factory = request.app.state.session_factory
    session = factory()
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
) -> CustomerService:
    return CustomerService(CustomerRepository(session), clock)


@router.post("", response_model=CustomerRead, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    service: CustomerService = Depends(get_service),
) -> CustomerRead:
    customer = service.create(
        name=payload.name, email=str(payload.email), phone=payload.phone
    )
    return CustomerRead.from_snapshot(customer)


@router.get("/{customer_id}", response_model=CustomerRead)
def get_customer(
    customer_id: int,
    service: CustomerService = Depends(get_service),
) -> CustomerRead:
    return CustomerRead.from_snapshot(service.get(customer_id))


@router.patch("/{customer_id}", response_model=CustomerRead)
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    service: CustomerService = Depends(get_service),
) -> CustomerRead:
    customer = service.update(
        customer_id,
        name=payload.name,
        email=str(payload.email) if payload.email is not None else None,
        phone=payload.phone,
        set_name="name" in payload.model_fields_set,
        set_email="email" in payload.model_fields_set,
        set_phone="phone" in payload.model_fields_set,
    )
    return CustomerRead.from_snapshot(customer)
