"""Expected failures in the notifications service."""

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
