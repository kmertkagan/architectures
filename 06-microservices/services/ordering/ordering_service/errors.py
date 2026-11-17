"""Expected failures in the ordering service."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    code = "error"

    def __init__(
        self, message: str, *, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class DomainError(AppError):
    code = "domain_error"


class ValidationError(DomainError):
    code = "validation_error"


class BusinessRuleViolation(DomainError):
    code = "conflict"


class NotFoundError(AppError):
    code = "not_found"

    @classmethod
    def for_resource(cls, resource: str, identifier: object) -> "NotFoundError":
        return cls(
            f"{resource.capitalize()} {identifier} was not found",
            details={"resource": resource, "id": identifier},
        )


class ConflictError(AppError):
    code = "conflict"


class RemoteUnavailableError(AppError):
    """A peer service failed or could not be reached.

    This is deliberately *not* a domain error. The order state is still
    consistent locally; the caller may retry. A real system would pair this
    with the outbox and saga patterns named in Phase 8.
    """

    code = "upstream_unavailable"

    def __init__(self, service: str, message: str) -> None:
        super().__init__(
            f"The {service} service is unavailable: {message}",
            details={"service": service, "reason": "upstream_failure"},
        )
        self.service = service
