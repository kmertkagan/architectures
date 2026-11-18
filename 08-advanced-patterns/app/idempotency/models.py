"""Idempotency record table.

Response bodies are stored base64-encoded so arbitrary JSON (and binary) bytes
survive a round trip through a text column without an encoding guess.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.database import Base, TimestampMixin, UTCDateTime


class IdempotencyRecordModel(TimestampMixin, Base):
    """One completed (non-5xx) mutation response keyed by client token."""

    __tablename__ = "idempotency_records"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(String(255), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )


__all__ = ["IdempotencyRecordModel"]
