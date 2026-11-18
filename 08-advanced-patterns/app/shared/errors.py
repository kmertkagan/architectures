"""One error vocabulary for every module and one HTTP edge.

A modular monolith has several domains but a single deployable. Sharing the
base error types keeps the edge uniform: the API adapter can map every module's
failures to the same envelope without knowing which module raised them.

The kernel still speaks in business terms. It never imports FastAPI and never
mentions an HTTP status code.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base class for every expected failure in the application."""

    code = "error"

    def __init__(
        self, message: str, *, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class DomainError(AppError):
    """A module invariant or business rule was violated."""

    code = "domain_error"


class ValidationError(DomainError):
    """A value object or entity rejected the supplied value."""

    code = "validation_error"


class BusinessRuleViolation(DomainError):
    """The operation is not allowed in the current state."""

    code = "conflict"


class NotFoundError(AppError):
    """A resource that another module or the caller asked for does not exist."""

    code = "not_found"

    @classmethod
    def for_resource(cls, resource: str, identifier: object) -> "NotFoundError":
        return cls(
            f"{resource.capitalize()} {identifier} was not found",
            details={"resource": resource, "id": identifier},
        )


class ConflictError(AppError):
    """The request conflicts with the current state of the system."""

    code = "conflict"


class IdempotencyConflictError(Exception):
    """An idempotency key was reused for a different request.

    Kept separate from ``AppError`` because it is raised inside middleware,
    where FastAPI's exception handlers are not in scope; the middleware maps it
    to the shared HTTP error envelope itself.
    """

    def __init__(
        self,
        key: str,
        message: str = "Idempotency key was reused with a different request",
    ) -> None:
        super().__init__(message)
        self.key = key
        self.message = message
