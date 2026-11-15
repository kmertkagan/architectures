"""Domain errors.

The domain speaks in business terms. It does not know what HTTP 404 or 409
means; the presentation layer is the only place that translates these errors
into status codes and a JSON envelope.
"""

from typing import Any


class DomainError(Exception):
    """Base class for every rule violation raised inside the domain."""

    code = "domain_error"

    def __init__(
        self, message: str, *, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class ValidationError(DomainError):
    """A value object or entity invariant was violated."""

    code = "validation_error"


class BusinessRuleViolation(DomainError):
    """A business operation is not allowed in the current state.

    Conflicts such as "insufficient stock" or "order cannot be cancelled" are
    domain decisions, so they stay here rather than leaking into use cases.
    """

    code = "conflict"
