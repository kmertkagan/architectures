"""HTTP response caching adapters.

The edge depends on the small :class:`~app.cache.ports.Cache` protocol, so the
memory adapter is the offline default and Redis can be swapped in through
composition without changing any middleware or domain code.
"""

from __future__ import annotations

from app.cache.invalidation import cache_key, invalidation_prefixes
from app.cache.memory import InMemoryCache
from app.cache.ports import Cache, NullCache
from app.cache.redis_cache import RedisCache

__all__ = [
    "Cache",
    "InMemoryCache",
    "NullCache",
    "RedisCache",
    "cache_key",
    "invalidation_prefixes",
]
