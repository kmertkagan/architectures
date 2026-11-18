"""Thread-safe in-process cache.

A monotonic clock is used rather than wall time so clock adjustments cannot
extend or shorten a TTL. FastAPI runs sync endpoints in a worker thread, so
every read/write is guarded by a lock.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.cache.ports import Cache


@dataclass(slots=True)
class _Entry:
    value: bytes
    expires_at: float


class InMemoryCache:
    """Process-local Cache with TTL expiry and prefix invalidation."""

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._entries: dict[str, _Entry] = {}
        self._hits = 0
        self._misses = 0
        self._sets = 0
        self._deletes = 0

    def get(self, key: str) -> bytes | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None and entry.expires_at <= self._clock():
                # Lazy eviction: no background timer is needed for a lab cache.
                del self._entries[key]
                entry = None
            if entry is None:
                self._misses += 1
                return None
            self._hits += 1
            return entry.value

    def set(self, key: str, value: bytes, ttl_seconds: int) -> None:
        with self._lock:
            self._entries[key] = _Entry(
                value=value, expires_at=self._clock() + max(ttl_seconds, 0)
            )
            self._sets += 1

    def delete_prefix(self, prefix: str) -> int:
        with self._lock:
            keys = [key for key in self._entries if key.startswith(prefix)]
            for key in keys:
                del self._entries[key]
            self._deletes += len(keys)
            return len(keys)

    def clear(self) -> None:
        with self._lock:
            self._deletes += len(self._entries)
            self._entries.clear()

    @property
    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "hits": self._hits,
                "misses": self._misses,
                "sets": self._sets,
                "deletes": self._deletes,
            }


__all__ = ["InMemoryCache"]
