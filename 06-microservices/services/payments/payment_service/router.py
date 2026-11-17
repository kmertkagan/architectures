"""Internal payment endpoints used by the ordering service."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from payment_service.clock import Clock
from payment_service.repository import PaymentRepository
from payment_service.schemas import ChargeRequest, PaymentRead
from payment_service.service import PaymentService

router = APIRouter(prefix="/internal/payments", tags=["internal"])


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
) -> PaymentService:
    return PaymentService(PaymentRepository(session), clock)


@router.post("/charge", response_model=PaymentRead)
def charge(
    payload: ChargeRequest,
    service: PaymentService = Depends(get_service),
) -> PaymentRead:
    payment = service.charge(
        order_id=payload.order_id,
        amount_cents=payload.amount_cents,
        card_number=payload.card_number,
        card_holder=payload.card_holder,
        order_reference=payload.order_reference,
    )
    return PaymentRead.from_snapshot(payment)


@router.get("/orders/{order_id}", response_model=PaymentRead)
def get_payment(
    order_id: int,
    service: PaymentService = Depends(get_service),
) -> PaymentRead:
    return PaymentRead.from_snapshot(service.get_by_order(order_id))


@router.post("/orders/{order_id}/refund", response_model=PaymentRead)
def refund(
    order_id: int,
    service: PaymentService = Depends(get_service),
) -> PaymentRead:
    return PaymentRead.from_snapshot(service.refund(order_id))
