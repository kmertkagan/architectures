"""Durable checkout saga orchestrator.

Why a saga? Checkout touches stock, orders, payments and notifications. In this
lab they share one database, so a single ACID transaction *could* have made the
whole operation atomic. That is deliberately not what this module does: each
step below is its own local transaction with an explicit compensating action.
That makes the failure modes visible and is the shape a real system needs when
the participants do not share a transaction manager.

All bookkeeping lives in ``saga_instances``. No card number and no in-memory
state is ever persisted; recovery reads the durable step log and either
finishes the confirmation (using the stored gateway reference) or compensates
without inventing a new charge.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.messaging.events import EventCollector, OrderLinePayload, OrderPlaced
from app.modules.catalog.contract import Catalog
from app.modules.customers.contract import Customers
from app.modules.ordering.contract import (
    CheckoutResult,
    OrderItemSnapshot,
    OrderSnapshot,
    OrderStatus,
    PaymentSnapshot,
    PaymentStatus,
)
from app.modules.ordering.domain import Cart, Order, OrderLineInput, Payment
from app.modules.ordering.payments import PaymentGateway, PaymentResult
from app.modules.ordering.repository import (
    CartRepository,
    OrderRepository,
    PaymentRepository,
)
from app.saga.models import SagaInstanceModel, SagaStatus
from app.saga.repository import SagaRepository
from app.shared.clock import Clock
from app.shared.errors import AppError, ConflictError

logger = logging.getLogger(__name__)

RESERVE_STOCK = "RESERVE_STOCK"
CREATE_ORDER = "CREATE_ORDER"
CHARGE_PAYMENT = "CHARGE_PAYMENT"
CONFIRM_ORDER = "CONFIRM_ORDER"
COMPENSATION = "COMPENSATION"

STEP_NAMES = (RESERVE_STOCK, CREATE_ORDER, CHARGE_PAYMENT, CONFIRM_ORDER)


class SagaPaused(RuntimeError):
    """A committed step was reached and the configured pause point fired.

    The saga is already durable in ``PAUSED`` state. Nothing is compensated:
    call ``python -m app.recover`` (or ``CheckoutSaga.recover``) to continue.
    """

    def __init__(self, saga_id: str, step: str) -> None:
        self.saga_id = saga_id
        self.step = step
        super().__init__(
            f"Saga {saga_id} is paused after the committed step {step}; "
            "it can be resumed with python -m app.recover"
        )


class CheckoutSaga:
    def __init__(
        self,
        *,
        session: Session,
        sagas: SagaRepository,
        customers: Customers,
        catalog: Catalog,
        carts: CartRepository,
        orders: OrderRepository,
        payments: PaymentRepository,
        events: EventCollector,
        gateway: PaymentGateway,
        clock: Clock,
        pause_after: str | None = None,
        on_commit: Callable[[], None] | None = None,
    ) -> None:
        self.session = session
        self.sagas = sagas
        self.customers = customers
        self.catalog = catalog
        self.carts = carts
        self.orders = orders
        self.payments = payments
        self.events = events
        self.gateway = gateway
        self.clock = clock
        self.pause_after = pause_after
        # The composition root supplies this hook so events recorded by a saga
        # step are written to the outbox *inside that step's transaction*. A
        # direct saga test can omit it and inspect the collector instead.
        self.on_commit = on_commit

    def _commit(self) -> None:
        """Persist a step atomically with any events it produced."""
        if self.on_commit is not None:
            self.on_commit()
        self.session.commit()

    # --- forward flow ------------------------------------------------------

    def execute(
        self, customer_id: int, *, card_number: str, card_holder: str
    ) -> CheckoutResult:
        customer = self.customers.get(customer_id)
        cart = self.carts.get_by_customer(customer_id)
        if cart is None or not cart.items:
            raise ConflictError(
                "Cart is empty",
                details={"reason": "empty_cart", "customer_id": customer_id},
            )

        lines = self._checkout_lines(cart)
        now = self.clock.now()
        saga = self.sagas.create(
            uuid4().hex,
            customer_id,
            {
                # Only a line snapshot and non-secret customer facts. The raw
                # card number never leaves this call and is never persisted.
                "customer_name": customer.name,
                "recipient": customer.email,
                "lines": [
                    {
                        "product_id": line.product_id,
                        "product_name": line.product_name,
                        "unit_price_cents": line.unit_price_cents,
                        "quantity": line.quantity,
                    }
                    for line in lines
                ],
                "amount_cents": sum(line.line_total_cents for line in lines),
                "steps": {},
            },
        )

        try:
            # 1. Stock is reserved with conditional UPDATEs; each successful
            #    reservation is recorded before the step is committed.
            self._reserve_stock(saga, lines)
            self._maybe_pause(saga, RESERVE_STOCK)

            # 2. The order and its pending payment are flushed to get ids.
            self._create_order(saga, now)
            self._maybe_pause(saga, CREATE_ORDER)

            # 3. The external call happens between two commits. Its outcome is
            #    durable, so recovery never needs the card again.
            charge = self._charge_payment(saga, card_number, card_holder)
            self._maybe_pause(saga, CHARGE_PAYMENT)

            # 4. Confirm (or compensate a decline).
            result = self._confirm_order(saga, charge, now)
            self._maybe_pause(saga, CONFIRM_ORDER)
            return result
        except SagaPaused:
            # An intentional pause is not a failure: recovery owns the rest.
            raise
        except Exception as exc:
            reason = exc.message if isinstance(exc, AppError) else str(exc)
            try:
                self._compensate(saga, reason=reason)
            except Exception as compensation_error:  # pragma: no cover
                logger.exception("Saga %s compensation failed", saga.saga_id)
                self.sagas.mark(
                    saga,
                    SagaStatus.FAILED,
                    failure_reason=(
                        f"{reason}; compensation failed: {compensation_error}"
                    ),
                )
                self._commit()
            raise

    def _reserve_stock(
        self, saga: SagaInstanceModel, lines: Sequence[OrderLineInput]
    ) -> None:
        step = self._steps(saga).get(RESERVE_STOCK, {})
        reserved: list[dict[str, int]] = list(step.get("reserved_lines", []))
        reserved_ids = {entry["product_id"] for entry in reserved}
        if step.get("reserved") and len(reserved) == len(lines):
            return

        for line in lines:
            if line.product_id in reserved_ids:
                continue
            if not self.catalog.reserve_stock(line.product_id, line.quantity):
                raise ConflictError(
                    f"Not enough stock for '{line.product_name}' anymore",
                    details={
                        "reason": "insufficient_stock",
                        "product_id": line.product_id,
                        "requested": line.quantity,
                    },
                )
            entry = {"product_id": line.product_id, "quantity": line.quantity}
            reserved.append(entry)
            reserved_ids.add(line.product_id)
            # Flush partial progress so a failure halfway through still knows
            # exactly which stock has to be released.
            self._update_step(saga, RESERVE_STOCK, {"reserved_lines": reserved})

        self.sagas.record_step(
            saga, RESERVE_STOCK, {"reserved": True, "reserved_lines": reserved}
        )
        self._commit()

    def _create_order(self, saga: SagaInstanceModel, now: datetime) -> Order:
        step = self._steps(saga).get(CREATE_ORDER, {})
        if step.get("order_created") and saga.order_id is not None:
            existing = self.orders.get(saga.order_id)
            if existing is not None:
                return existing

        lines = [
            OrderLineInput(
                product_id=line["product_id"],
                product_name=line["product_name"],
                unit_price_cents=line["unit_price_cents"],
                quantity=line["quantity"],
            )
            for line in self._payload(saga)["lines"]
        ]
        order = Order.create(customer_id=saga.customer_id, lines=lines, now=now)
        self.orders.add(order)
        assert order.id is not None

        payment = Payment.create_pending(
            order_id=order.id,
            amount=order.total,
            provider=self.gateway.provider_name,
            now=now,
        )
        self.payments.add(payment)
        order.attach_payment(payment)

        saga.order_id = order.id
        self.sagas.record_step(
            saga,
            CREATE_ORDER,
            {
                "order_created": True,
                "order_id": order.id,
                "amount_cents": order.total.cents,
            },
        )
        self._commit()
        return order

    def _charge_payment(
        self, saga: SagaInstanceModel, card_number: str, card_holder: str
    ) -> PaymentResult:
        step = self._steps(saga).get(CHARGE_PAYMENT, {})
        if step.get("charged"):
            return PaymentResult(
                success=bool(step.get("success")),
                reference=step.get("reference"),
                failure_reason=step.get("failure_reason"),
            )

        order_id = saga.order_id
        if order_id is None:
            raise ValueError(f"Saga {saga.saga_id} has no order to charge")
        order = self.orders.get(order_id)
        if order is None:  # pragma: no cover - the step is committed first
            raise LookupError(f"Order {order_id} does not exist")

        result = self.gateway.charge(
            amount_cents=order.total.cents,
            card_number=card_number,
            card_holder=card_holder,
            order_reference=f"ORDER-{order.id}",
        )
        self.sagas.record_step(
            saga,
            CHARGE_PAYMENT,
            {
                "charged": True,
                "success": result.success,
                "reference": result.reference,
                "failure_reason": result.failure_reason,
            },
        )
        self._commit()
        return result

    def _confirm_order(
        self, saga: SagaInstanceModel, charge: PaymentResult, now: datetime
    ) -> CheckoutResult:
        if not charge.success:
            reason = charge.failure_reason or "declined"
            self._compensate(saga, reason=reason)
            order = self._require_order(saga)
            return CheckoutResult(
                order=self._order_snapshot(order), declined=True, reason=reason
            )

        if not self._steps(saga).get(CONFIRM_ORDER, {}).get("confirmed"):
            order = self._require_order(saga)
            payment = order.payment
            if payment is not None:
                payment.mark_succeeded(charge.reference or "", now)
                self.payments.save(payment)
            order.mark_confirmed(now)
            self.orders.save(order)

            cart = self.carts.get_by_customer(saga.customer_id)
            if cart is not None:
                cart.clear(now)
                self.carts.save(cart)

            self.events.add(self._order_placed(saga, order, now))
            self.sagas.record_step(
                saga, CONFIRM_ORDER, {"confirmed": True, "event_added": True}
            )

        self.sagas.mark(saga, SagaStatus.COMPLETED, now=now)
        self._commit()
        return CheckoutResult(
            order=self._order_snapshot(self._require_order(saga)), declined=False
        )

    # --- recovery ----------------------------------------------------------

    def recover(self, saga_id: str) -> bool:
        """Resume or compensate one non-terminal saga. Safe to call twice."""
        saga = self.sagas.get(saga_id)
        if saga is None:
            return False
        if saga.status in {
            SagaStatus.COMPLETED.value,
            SagaStatus.COMPENSATED.value,
            SagaStatus.FAILED.value,
        }:
            return False

        now = self.clock.now()
        steps = self._steps(saga)

        if steps.get(CONFIRM_ORDER, {}).get("confirmed"):
            # e.g. paused after the confirmation commit: no second event.
            self.sagas.mark(saga, SagaStatus.COMPLETED, now=now)
            self._commit()
            return True

        if saga.status == SagaStatus.COMPENSATING.value:
            self._compensate(
                saga,
                reason=steps.get(COMPENSATION, {}).get("reason", "recovery"),
            )
            return True

        charge = steps.get(CHARGE_PAYMENT, {})
        if not charge.get("charged"):
            # A pause before CHARGE_PAYMENT means we have no card and no
            # gateway result. Never invent a charge: compensate instead.
            self._compensate(
                saga,
                reason=steps.get(COMPENSATION, {}).get(
                    "reason", "recovered before payment"
                ),
            )
            return True

        self._confirm_order(
            saga,
            PaymentResult(
                success=bool(charge.get("success")),
                reference=charge.get("reference"),
                failure_reason=charge.get("failure_reason"),
            ),
            now,
        )
        return True

    def recover_all(self) -> int:
        changed = 0
        for saga in self.sagas.find_recoverable():
            if self.recover(saga.saga_id):
                changed += 1
        return changed

    # --- compensation ------------------------------------------------------

    def _compensate(
        self, saga: SagaInstanceModel, *, reason: str
    ) -> None:
        """Undo every completed forward step, idempotently, in one transaction."""
        now = self.clock.now()
        self.sagas.mark(saga, SagaStatus.COMPENSATING, failure_reason=reason)

        steps = self._steps(saga)
        reserve = steps.get(RESERVE_STOCK, {})
        released: list[dict[str, int]] = list(reserve.get("released_lines", []))
        released_keys = {
            (entry["product_id"], entry["quantity"]) for entry in released
        }
        for entry in reserve.get("reserved_lines", []):
            key = (entry["product_id"], entry["quantity"])
            if key in released_keys:
                continue
            self.catalog.release_stock(entry["product_id"], entry["quantity"])
            released.append(entry)
            released_keys.add(key)
        if len(released) != len(reserve.get("released_lines", [])):
            self._update_step(
                saga, RESERVE_STOCK, {"released_lines": released, "released": True}
            )

        order_id = saga.order_id or steps.get(CREATE_ORDER, {}).get("order_id")
        if order_id is not None:
            order = self.orders.get(order_id)
            if order is not None:
                payment = order.payment
                if payment is not None:
                    if (
                        payment.status == PaymentStatus.SUCCESS
                        and payment.provider_reference
                    ):
                        self.gateway.refund(
                            provider_reference=payment.provider_reference,
                            amount_cents=payment.amount.cents,
                        )
                        payment.mark_refunded(now)
                    elif payment.status != PaymentStatus.REFUNDED:
                        payment.mark_failed(reason, now)
                    self.payments.save(payment)

                if order.status == OrderStatus.CONFIRMED:
                    order.cancel(now)
                elif order.status != OrderStatus.CANCELLED:
                    order.mark_payment_failed(now)
                self.orders.save(order)

        self._update_step(
            saga, COMPENSATION, {"compensated": True, "reason": reason}
        )
        self.sagas.mark(
            saga,
            SagaStatus.COMPENSATED,
            failure_reason=reason,
            now=now,
        )
        self._commit()

    # --- internals ---------------------------------------------------------

    def _maybe_pause(self, saga: SagaInstanceModel, step: str) -> None:
        if self.pause_after != step:
            return
        self.sagas.mark(saga, SagaStatus.PAUSED)
        self._commit()
        raise SagaPaused(saga.saga_id, step)

    @staticmethod
    def _payload(saga: SagaInstanceModel) -> dict[str, Any]:
        return json.loads(saga.payload_json)

    @classmethod
    def _steps(cls, saga: SagaInstanceModel) -> dict[str, Any]:
        return cls._payload(saga).setdefault("steps", {})

    def _update_step(
        self, saga: SagaInstanceModel, step: str, data: dict[str, Any]
    ) -> None:
        """Merge durable facts without touching status or the step cursor."""
        payload = self._payload(saga)
        steps = payload.setdefault("steps", {})
        steps[step] = {**steps.get(step, {}), **data}
        saga.payload_json = json.dumps(payload)
        self.session.flush()

    def _require_order(self, saga: SagaInstanceModel) -> Order:
        if saga.order_id is None:
            raise ValueError(f"Saga {saga.saga_id} has no order")
        order = self.orders.get(saga.order_id)
        if order is None:  # pragma: no cover - the step is committed first
            raise LookupError(f"Order {saga.order_id} does not exist")
        return order

    def _order_placed(
        self, saga: SagaInstanceModel, order: Order, now: datetime
    ) -> OrderPlaced:
        payload = self._payload(saga)
        return OrderPlaced(
            event_id=uuid4().hex,
            occurred_at=now,
            order_id=order.id,  # type: ignore[arg-type]
            customer_id=saga.customer_id,
            customer_name=payload.get("customer_name", ""),
            recipient=payload.get("recipient", ""),
            amount_cents=order.total.cents,
            items=tuple(
                OrderLinePayload(
                    product_id=item.product_id,
                    product_name=item.product_name,
                    quantity=item.quantity,
                    unit_price_cents=item.unit_price.cents,
                    line_total_cents=item.line_total.cents,
                )
                for item in order.items
            ),
        )

    def _checkout_lines(self, cart: Cart) -> list[OrderLineInput]:
        """Same validation as the Phase 5 checkout, including its errors."""
        lines: list[OrderLineInput] = []
        for item in cart.items:
            product = self.catalog.find_product(item.product_id)
            if product is None or not product.is_active:
                raise ConflictError(
                    "A product in the cart is no longer available",
                    details={
                        "reason": "product_unavailable",
                        "product_id": item.product_id,
                    },
                )
            if item.quantity > product.stock_quantity:
                raise ConflictError(
                    f"Only {product.stock_quantity} unit(s) of "
                    f"'{product.name}' are available",
                    details={
                        "reason": "insufficient_stock",
                        "product_id": item.product_id,
                        "requested": item.quantity,
                        "available": product.stock_quantity,
                    },
                )
            lines.append(
                OrderLineInput(
                    product_id=item.product_id,
                    product_name=product.name,
                    unit_price_cents=product.price_cents,
                    quantity=item.quantity,
                )
            )
        return lines

    @staticmethod
    def _order_snapshot(order: Order) -> OrderSnapshot:
        if order.id is None or order.created_at is None or order.updated_at is None:
            raise ValueError("Cannot snapshot an unsaved order")

        payment = order.payment
        payment_snapshot = (
            PaymentSnapshot(
                status=payment.status,
                provider=payment.provider,
                provider_reference=payment.provider_reference,
                failure_reason=payment.failure_reason,
                amount_cents=payment.amount.cents,
                created_at=payment.created_at,
            )
            if payment is not None
            else None
        )

        return OrderSnapshot(
            id=order.id,
            customer_id=order.customer_id,
            status=order.status,
            total_cents=order.total.cents,
            items=[
                OrderItemSnapshot(
                    product_id=item.product_id,
                    product_name=item.product_name,
                    quantity=item.quantity,
                    unit_price_cents=item.unit_price.cents,
                    line_total_cents=item.line_total.cents,
                )
                for item in order.items
            ],
            payment=payment_snapshot,
            created_at=order.created_at,
            updated_at=order.updated_at,
            cancelled_at=order.cancelled_at,
        )


__all__ = ["CheckoutSaga", "SagaPaused"]
