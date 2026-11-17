"""One error vocabulary for commands, queries and one HTTP edge.

The kernel speaks in business terms. It never imports FastAPI and never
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
    """A write-side invariant or business rule was violated."""

    code = "domain_error"


class ValidationError(DomainError):
    """A value object or entity rejected the supplied value."""

    code = "validation_error"


class BusinessRuleViolation(DomainError):
    """The operation is not allowed in the current state."""

    code = "conflict"


class NotFoundError(AppError):
    """A resource that the caller asked for does not exist."""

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


class ProjectionError(AppError):
    """A committed write could not be projected into the read model.

    The write is already durable when this happens: the read model is stale
    until a rebuild or a retry repairs it. That asymmetry is the price of two
    models and the reason Phase 8 adds an outbox.
    """

    code = "projection_error"
