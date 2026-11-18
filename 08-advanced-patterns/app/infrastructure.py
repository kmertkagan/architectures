"""Cross-cutting HTTP infrastructure: response cache and request idempotency.

Both concerns live at the edge rather than in a domain module: they describe a
transport-level concern (a replayed HTTP response), not a business rule. The
middleware runs around the whole app, so it can short-circuit a GET without
entering a request scope and replay a mutation without reaching an endpoint.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request

from app.cache.invalidation import cache_key, invalidation_prefixes
from app.cache.ports import Cache, NullCache
from app.idempotency.store import IdempotencyStore
from app.shared.errors import IdempotencyConflictError

logger = logging.getLogger(__name__)

_API_PREFIX = "/api/v1/"
_MUTATION_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_NON_API_PATHS = frozenset({"/docs", "/redoc", "/openapi.json"})


async def _iter_chunks(chunks: list[bytes]):
    for chunk in chunks:
        yield chunk


async def read_response_body(response: Response) -> bytes:
    """Drain ``response.body_iterator`` into bytes (await this helper).

    ``call_next`` hands back a streaming response whose body has not been
    produced yet; buffering it is what lets us store the exact bytes both in
    the cache and in the idempotency table. The iterator is restored so the
    original response remains usable by callers that keep it.
    """
    buffered = getattr(response, "body", None)
    if buffered is not None:
        return bytes(buffered)

    iterator = getattr(response, "body_iterator", None)
    if iterator is None:
        return b""

    chunks: list[bytes] = []
    async for chunk in iterator:
        if isinstance(chunk, memoryview):
            chunk = chunk.tobytes()
        elif isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        chunks.append(bytes(chunk))
    response.body_iterator = _iter_chunks(chunks)
    return b"".join(chunks)


def _rebuild_response(original: Response, body: bytes) -> Response:
    """Copy status and content-type after a body iterator has been consumed."""
    content_type = original.media_type or original.headers.get("content-type")
    headers = {
        key: value
        for key, value in original.headers.items()
        if key.lower() not in {"content-length", "content-type"}
    }
    return Response(
        content=body,
        status_code=original.status_code,
        headers=headers,
        media_type=content_type,
    )


def _request_hash(method: str, path: str, body: bytes) -> str:
    """Fingerprint method + path + raw body with unambiguous separators."""
    digest = hashlib.sha256()
    digest.update(method.upper().encode("utf-8"))
    digest.update(b"\n")
    digest.update(path.encode("utf-8"))
    digest.update(b"\n")
    digest.update(body)
    return digest.hexdigest()


def _conflict_response(exc: IdempotencyConflictError) -> JSONResponse:
    """Use the app's error envelope without relying on exception handlers."""
    return JSONResponse(
        status_code=409,
        content={
            "error": {
                "code": "idempotency_conflict",
                "message": exc.message,
                "details": {"key": exc.key},
            }
        },
    )


class AdvancedPatternsMiddleware(BaseHTTPMiddleware):
    """Cache safe GETs and make keyed mutations replayable."""

    def __init__(self, app: Any, application: Any) -> None:
        super().__init__(app)
        self.application = application
        self.cache: Cache = getattr(application, "cache", None) or NullCache()
        self.cache_enabled = bool(getattr(application, "cache_enabled", True))
        self.cache_ttl_seconds = int(getattr(application, "cache_ttl_seconds", 30))
        self.settings = getattr(application, "settings", None)

        factory = getattr(application, "new_session", None) or getattr(
            application, "_session_factory"
        )
        self.idempotency_store: IdempotencyStore = getattr(
            application, "idempotency_store", None
        ) or IdempotencyStore(factory)

    @property
    def _cache(self) -> Cache:
        # Read live so tests (and runtime toggles) can flip CACHE_ENABLED
        # without rebuilding the ASGI middleware stack.
        return getattr(self.application, "cache", self.cache)

    @property
    def _cache_enabled_now(self) -> bool:
        return bool(getattr(self.application, "cache_enabled", self.cache_enabled))

    @property
    def _cache_ttl_now(self) -> int:
        return int(
            getattr(self.application, "cache_ttl_seconds", self.cache_ttl_seconds)
        )

    @staticmethod
    def _is_cacheable_get(request: Request) -> bool:
        path = request.url.path
        if request.method != "GET" or not path.startswith(_API_PREFIX):
            return False
        return path.rstrip("/") not in _NON_API_PATHS

    def _cache_get(self, key: str) -> bytes | None:
        try:
            return self._cache.get(key)
        except Exception as exc:  # cache is best-effort, never a request failure
            logger.warning("Cache read failed for %s: %s", key, exc)
            return None

    def _cache_set(self, key: str, body: bytes) -> None:
        try:
            self._cache.set(key, body, self._cache_ttl_now)
        except Exception as exc:
            logger.warning("Cache write failed for %s: %s", key, exc)

    def _invalidate(self, method: str, path: str) -> None:
        # Invalidation is only reached after call_next produced a < 500
        # response, i.e. after the endpoint's unit of work completed. Evicting
        # on a failed/rolled-back mutation would throw away perfectly good
        # cached reads. (In a fully async stack this hook belongs on the
        # transaction's after-commit event; here the successful response is
        # the commit boundary.)
        for prefix in invalidation_prefixes(method, path):
            try:
                self._cache.delete_prefix(prefix)
            except Exception as exc:
                logger.warning("Cache invalidation failed for %s: %s", prefix, exc)

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        method = request.method.upper()
        path = request.url.path
        try:
            if self._is_cacheable_get(request):
                return await self._dispatch_get(request, call_next, path)
            if method in _MUTATION_METHODS:
                return await self._dispatch_mutation(request, call_next, method, path)
            return await call_next(request)
        except IdempotencyConflictError as exc:
            # Middleware exceptions bypass FastAPI's exception handlers.
            return _conflict_response(exc)

    async def _dispatch_get(
        self, request: Request, call_next: RequestResponseEndpoint, path: str
    ) -> Response:
        # Only reached for GET requests (see dispatch), so the key method is
        # fixed; never store mutable request state on the shared middleware.
        key = cache_key("GET", path, request.url.query)
        if self._cache_enabled_now:
            hit = self._cache_get(key)
            if hit is not None:
                logger.debug("Cache hit for %s", key)
                return Response(
                    content=hit,
                    status_code=200,
                    media_type="application/json",
                    headers={"x-cache": "HIT"},
                )
            logger.debug("Cache miss for %s", key)

        response = await call_next(request)
        if self._cache_enabled_now and response.status_code == 200:
            body = await read_response_body(response)
            self._cache_set(key, body)
            result = _rebuild_response(response, body)
            result.headers["x-cache"] = "MISS"
            return result
        return response

    async def _dispatch_mutation(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
        method: str,
        path: str,
    ) -> Response:
        idempotency_key = request.headers.get("Idempotency-Key")
        request_hash: str | None = None
        if idempotency_key:
            # Reading the body here is safe: BaseHTTPMiddleware replays a cached
            # body to the downstream app.
            raw_body = await request.body()
            request_hash = _request_hash(method, path, raw_body)
            replay = self.idempotency_store.lookup(
                idempotency_key, method, path, request_hash
            )
            if replay is not None:
                status_code, body, content_type = replay
                logger.debug("Idempotent replay for key %s", idempotency_key)
                return Response(
                    content=body,
                    status_code=status_code,
                    media_type=content_type,
                )

        response = await call_next(request)
        if response.status_code >= 500:
            # A 5xx is not a durable outcome: let the client retry for real.
            return response

        body: bytes | None = None
        if idempotency_key and request_hash is not None:
            body = await read_response_body(response)
            content_type = (
                response.media_type
                or response.headers.get("content-type")
                or "application/json"
            )
            self.idempotency_store.store(
                idempotency_key,
                method,
                path,
                request_hash,
                response.status_code,
                body,
                content_type,
            )

        self._invalidate(method, path)
        if body is not None:
            return _rebuild_response(response, body)
        return response


__all__ = ["AdvancedPatternsMiddleware", "read_response_body"]
