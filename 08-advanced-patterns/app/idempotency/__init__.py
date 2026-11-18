"""Request idempotency persistence.

A client-supplied key plus the request fingerprint makes a retried mutation
safe: the first response is stored and replayed, while the same key with a
different payload is a hard conflict instead of a silent duplicate.
"""

from __future__ import annotations

from app.idempotency.models import IdempotencyRecordModel
from app.idempotency.store import IdempotencyStore

__all__ = ["IdempotencyRecordModel", "IdempotencyStore"]
