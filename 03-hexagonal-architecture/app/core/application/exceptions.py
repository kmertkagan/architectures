"""Application errors.

These describe orchestration outcomes ("the customer does not exist", "the
gateway declined") rather than entity invariants. The presentation layer maps
them to HTTP status codes and the shared error envelope.
"""

from typing import Any


class ApplicationError(Exception):
    code = "application_error"

    def __init__(
        self, message: str, *, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class NotFoundError(ApplicationError):
    code = "not_found"

    @classmethod
    def for_resource(cls, resource: str, identifier: object) -> "NotFoundError":
        return cls(
            f"{resource.capitalize()} {identifier} was not found",
            details={"resource": resource, "id": identifier},
        )


class ConflictError(ApplicationError):
    code = "conflict"


class PaymentDeclinedError(ApplicationError):
    code = "payment_declined"

    def __init__(self, *, order_id: int, reason: str) -> None:
        super().__init__(
            "Payment was declined",
            details={"order_id": order_id, "reason": reason},
        )
        self.order_id = order_id
        self.reason = reason
