"""Translate application errors into one HTTP error shape.

This is the only module that knows both vocabularies: the application never
imports FastAPI or HTTP status codes.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.schemas.common import ErrorBody, ErrorResponse
from app.shared.errors import (
    BusinessRuleViolation,
    ConflictError,
    NotFoundError,
    ProjectionError,
    ValidationError,
)

logger = logging.getLogger(__name__)


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, details=details)
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


def _http_error_code(status_code: int) -> str:
    return {404: "not_found", 405: "method_not_allowed"}.get(status_code, "http_error")


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(NotFoundError)
    async def _handle_not_found(_: Request, exc: NotFoundError) -> JSONResponse:
        return _error_response(404, exc.code, exc.message, exc.details)

    @app.exception_handler(ConflictError)
    async def _handle_conflict(_: Request, exc: ConflictError) -> JSONResponse:
        return _error_response(409, exc.code, exc.message, exc.details)

    @app.exception_handler(BusinessRuleViolation)
    async def _handle_business_rule(
        _: Request, exc: BusinessRuleViolation
    ) -> JSONResponse:
        return _error_response(409, exc.code, exc.message, exc.details)

    @app.exception_handler(ValidationError)
    async def _handle_validation(_: Request, exc: ValidationError) -> JSONResponse:
        return _error_response(422, exc.code, exc.message, exc.details)

    @app.exception_handler(ProjectionError)
    async def _handle_projection(_: Request, exc: ProjectionError) -> JSONResponse:
        # The write is already committed. The correct client reaction is to
        # retry the read later (or to run a rebuild), not to repeat the write.
        return _error_response(503, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        return _error_response(
            422,
            "validation_error",
            "Request validation failed",
            {"errors": errors},
        )

    @app.exception_handler(IntegrityError)
    async def _handle_integrity(_: Request, exc: IntegrityError) -> JSONResponse:
        # Commands pre-check duplicates, but a race between two requests can
        # still reach the database constraint. Never leak SQL details.
        logger.warning("Database constraint violation: %s", exc)
        return _error_response(
            409,
            "conflict",
            "The request violates a database constraint",
            {"reason": "constraint_violation"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "HTTP error"
        return _error_response(exc.status_code, _http_error_code(exc.status_code), message)
