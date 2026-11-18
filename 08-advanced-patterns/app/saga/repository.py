"""Saga persistence: load, merge step data and flush.

The repository never commits. The orchestrator decides where a local
transaction ends; that is the point of the pattern.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.saga.models import (
    RECOVERABLE_STATUSES,
    TERMINAL_STATUSES,
    SagaInstanceModel,
    SagaStatus,
)
from app.shared.database import utc_now


class SagaRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(
        self, saga_id: str, customer_id: int, payload: dict[str, Any]
    ) -> SagaInstanceModel:
        instance = SagaInstanceModel(
            saga_id=saga_id,
            customer_id=customer_id,
            status=SagaStatus.RUNNING.value,
            payload_json=json.dumps(payload),
        )
        self.session.add(instance)
        self.session.flush()
        return instance

    def get(self, saga_id: str) -> SagaInstanceModel | None:
        return self.session.scalar(
            select(SagaInstanceModel).where(SagaInstanceModel.saga_id == saga_id)
        )

    def save(self, instance: SagaInstanceModel) -> None:
        """Flush pending changes; the caller owns the transaction boundary."""
        self.session.flush()

    def find_recoverable(self) -> list[SagaInstanceModel]:
        return list(
            self.session.scalars(
                select(SagaInstanceModel)
                .where(SagaInstanceModel.status.in_(RECOVERABLE_STATUSES))
                .order_by(SagaInstanceModel.id)
            )
        )

    def record_step(
        self, instance: SagaInstanceModel, step: str, data: dict[str, Any]
    ) -> None:
        """Record a committed step's durable facts and advance the cursor.

        ``data`` is merged into ``payload_json["steps"][step]`` so a step can be
        retried safely once some of its facts are already present.
        """
        payload = json.loads(instance.payload_json)
        steps = payload.setdefault("steps", {})
        steps[step] = {**steps.get(step, {}), **data}
        instance.payload_json = json.dumps(payload)
        instance.current_step = step

        # A pause is set by the orchestrator after the step commits. Recording
        # a later step resumes the saga, but recording an in-flight step must
        # not overwrite an explicit pause.
        if instance.status != SagaStatus.PAUSED.value:
            instance.status = SagaStatus.RUNNING.value
        self.session.flush()

    def mark(
        self,
        instance: SagaInstanceModel,
        status: SagaStatus,
        *,
        failure_reason: str | None = None,
        now: datetime | None = None,
    ) -> None:
        value = status.value if isinstance(status, SagaStatus) else str(status)
        instance.status = value
        if failure_reason is not None:
            instance.failure_reason = failure_reason
        if value in TERMINAL_STATUSES:
            instance.completed_at = now or utc_now()
        self.session.flush()


__all__ = ["SagaRepository"]
