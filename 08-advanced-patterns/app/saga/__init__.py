"""Durable checkout saga.

Checkout is modelled as a sequence of separate local transactions recorded in
``saga_instances``. Every step is committed on its own and carries an explicit
compensation, so a crash between steps can be resumed by ``python -m app.recover``.

One database could have made the original checkout atomic with a single
transaction. The lab deliberately splits it: the failure modes (stock reserved
but no order, order created but payment declined, payment charged but order not
confirmed) are exactly what a saga has to reason about when the steps really do
live in different services.
"""

from __future__ import annotations

from app.saga.models import SagaInstanceModel, SagaStatus
from app.saga.repository import SagaRepository

__all__ = ["SagaInstanceModel", "SagaRepository", "SagaStatus"]
