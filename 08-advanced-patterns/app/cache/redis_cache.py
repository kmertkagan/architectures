"""Redis cache adapter.

Redis is optional: ``redis`` is imported only when this adapter is actually
used, so the default memory mode runs in an offline environment. The cache is
best-effort by design — a broken cache must never turn a healthy API request
into a 500, so every Redis failure degrades to a miss or a no-op.
"""

from __future__ import annotations

import logging
from typing import Any

from app.cache.ports import Cache

logger = logging.getLogger(__name__)


class RedisCache:
    """Redis-backed Cache using ``get``/``setex``/``scan_iter``."""

    def __init__(
        self,
        url: str = "redis://localhost:6379/0",
        *,
        redis_client: Any | None = None,
    ) -> None:
        self._url = url
        self._client = redis_client
        self._hits = 0
        self._misses = 0
        self._sets = 0
        self._deletes = 0

    @property
    def client(self) -> Any:
        """Lazily create the client so memory mode needs no ``redis`` install."""
        if self._client is None:
            import redis  # noqa: PLC0415 - deliberate optional dependency

            self._client = redis.Redis.from_url(self._url)
        return self._client

    def get(self, key: str) -> bytes | None:
        try:
            value = self.client.get(key)
        except Exception as exc:  # connection, timeout, wrong scheme, ...
            logger.warning("Redis cache GET failed for %s: %s", key, exc)
            self._misses += 1
            return None
        if value is None:
            self._misses += 1
            return None
        self._hits += 1
        return bytes(value)

    def set(self, key: str, value: bytes, ttl_seconds: int) -> None:
        try:
            self.client.setex(key, max(ttl_seconds, 1), value)
            self._sets += 1
        except Exception as exc:
            logger.warning("Redis cache SET failed for %s: %s", key, exc)

    def delete_prefix(self, prefix: str) -> int:
        deleted = 0
        try:
            for key in self.client.scan_iter(match=prefix + "*"):
                if self.client.delete(key):
                    deleted += 1
        except Exception as exc:
            logger.warning("Redis cache prefix delete failed for %s: %s", prefix, exc)
        self._deletes += deleted
        return deleted

    def clear(self) -> None:
        """Delete every key visible to this client (same DB as ``set``)."""
        self.delete_prefix("")

    @property
    def stats(self) -> dict[str, int]:
        return {
            "hits": self._hits,
            "misses": self._misses,
            "sets": self._sets,
            "deletes": self._deletes,
        }


__all__ = ["RedisCache"]
