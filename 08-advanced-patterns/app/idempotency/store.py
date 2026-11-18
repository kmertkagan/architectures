"""Persistence for idempotent HTTP mutations.

The store owns its own short-lived sessions: it is called from middleware,
outside the request scope, and must not join the business transaction. Only
completed responses (status < 500) are ever written, so a server failure can be
retried for real instead of being replayed as a permanent error.
"""

from __future__ import annotations

import base64
from collections.abc import Callable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.idempotency.models import IdempotencyRecordModel
from app.shared.database import utc_now
from app.shared.errors import IdempotencyConflictError


def _encode(body: bytes) -> str:
    return base64.b64encode(body).decode("ascii")


def _decode(value: str) -> bytes:
    return base64.b64decode(value.encode("ascii"))


class IdempotencyStore:
    """Look up and record responses for ``Idempotency-Key`` requests."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def lookup(
        self, key: str, method: str, path: str, request_hash: str
    ) -> tuple[int, bytes, str] | None:
        """Replay a stored response, or raise on a key reused for another request.

        The fingerprint includes method, path and body because keys are chosen
        by clients: scoping prevents a token for "create customer A" from being
        replayed for "cancel order 7" merely because the client reused a value.
        """
        session = self._session_factory()
        try:
            record = session.get(IdempotencyRecordModel, key)
            if record is None:
                return None
            if (
                record.method != method
                or record.path != path
                or record.request_hash != request_hash
            ):
                raise IdempotencyConflictError(key)
            return (
                record.status_code,
                _decode(record.response_body),
                record.content_type,
            )
        finally:
            session.close()

    def store(
        self,
        key: str,
        method: str,
        path: str,
        request_hash: str,
        status_code: int,
        body: bytes,
        content_type: str,
    ) -> None:
        """Persist a replayable response; tolerate a concurrent duplicate.

        Two identical retries can race past ``lookup``. The primary key decides
        the winner; the loser re-reads the row and stays quiet only when it is
        the very same request, otherwise the client gets a 409.
        """
        session = self._session_factory()
        try:
            session.add(
                IdempotencyRecordModel(
                    key=key,
                    method=method,
                    path=path,
                    request_hash=request_hash,
                    status_code=status_code,
                    response_body=_encode(body),
                    content_type=content_type,
                    completed_at=utc_now(),
                )
            )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                existing = session.get(IdempotencyRecordModel, key)
                if (
                    existing is None
                    or existing.method != method
                    or existing.path != path
                    or existing.request_hash != request_hash
                ):
                    raise IdempotencyConflictError(key) from None
                return
        finally:
            session.close()


__all__ = ["IdempotencyStore"]
