"""The cache port and a no-op adapter.

Only the HTTP edge imports this module. It deals in opaque bytes so a cached
JSON body can be replayed without re-serialising it (and so a future binary
response would work just as well).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Cache(Protocol):
    """Minimal byte-oriented cache contract used by the middleware."""

    def get(self, key: str) -> bytes | None:
        """Return the stored bytes, or ``None`` for a miss."""
        ...

    def set(self, key: str, value: bytes, ttl_seconds: int) -> None:
        """Store bytes with a bounded lifetime."""
        ...

    def delete_prefix(self, prefix: str) -> int:
        """Delete every key starting with ``prefix``; return the count."""
        ...

    def clear(self) -> None:
        """Drop every entry owned by this cache."""
        ...

    @property
    def stats(self) -> dict[str, int]:
        """Local counters; at least ``hits``, ``misses``, ``sets``, ``deletes``."""
        ...


class NullCache:
    """Cache that stores nothing, used when caching is disabled.

    It still satisfies the protocol so the middleware needs no branch for a
    disabled cache beyond the ``cache_enabled`` flag.
    """

    def get(self, key: str) -> None:
        return None

    def set(self, key: str, value: bytes, ttl_seconds: int) -> None:
        return None

    def delete_prefix(self, prefix: str) -> int:
        return 0

    def clear(self) -> None:
        return None

    @property
    def stats(self) -> dict[str, int]:
        return {"hits": 0, "misses": 0, "sets": 0, "deletes": 0}
