"""Persistence model for durable checkout sagas.

The saga instance is the durable state machine: all progress, all compensations
and the reason for a failure live in ``payload_json`` / ``failure_reason``, never
in Python memory. A new process can therefore resume or compensate any saga by
reading this row alone.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.database import Base, TimestampMixin, UTCDateTime


class SagaStatus(str, Enum):
    """Lifecycle of a saga instance."""

    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPENSATING = "COMPENSATING"
    COMPENSATED = "COMPENSATED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


TERMINAL_STATUSES = frozenset(
    {
        SagaStatus.COMPENSATED.value,
        SagaStatus.COMPLETED.value,
        SagaStatus.FAILED.value,
    }
)

RECOVERABLE_STATUSES = (
    SagaStatus.RUNNING.value,
    SagaStatus.PAUSED.value,
    SagaStatus.COMPENSATING.value,
)


class SagaInstanceModel(TimestampMixin, Base):
    """One checkout saga, including its durable step log."""

    __tablename__ = "saga_instances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    saga_id: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    saga_type: Mapped[str] = mapped_column(
        String(64), default="checkout", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), default=SagaStatus.RUNNING.value, index=True, nullable=False
    )
    current_step: Mapped[str | None] = mapped_column(String(64), nullable=True)
    customer_id: Mapped[int] = mapped_column(Integer, nullable=False)
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )


__all__ = [
    "RECOVERABLE_STATUSES",
    "TERMINAL_STATUSES",
    "SagaInstanceModel",
    "SagaStatus",
]
