"""Gateway error handling and response forwarding.

An upstream error envelope is forwarded untouched. Only transport failures are
invented here, because no service produced an answer to forward.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from gateway.schemas import ErrorBody, ErrorResponse
from gateway.upstream import UpstreamResponse, UpstreamUnavailable

logger = logging.getLogger(__name__)


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, details=details)
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


def forward(response: UpstreamResponse) -> JSONResponse:
    """Return exactly what the owning service answered."""
    if response.body is None:
        return error_response(
            502,
            "invalid_upstream_response",
            "A service returned a response that is not JSON",
        )
    return JSONResponse(status_code=response.status_code, content=response.body)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(UpstreamUnavailable)
    async def _unavailable(_: Request, exc: UpstreamUnavailable) -> JSONResponse:
        logger.warning("Upstream unavailable: %s", exc.service)
        return error_response(
            502,
            "upstream_unavailable",
            f"The {exc.service} service could not be reached",
            {"service": exc.service},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        return error_response(
            422,
            "validation_error",
            "Request validation failed",
            {"errors": errors},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(
            exc.status_code, "http_error"
        )
        message = exc.detail if isinstance(exc.detail, str) else "HTTP error"
        return error_response(exc.status_code, code, message)
