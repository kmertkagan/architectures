"""Business exceptions raised by the service layer.

Services never import FastAPI or HTTP status codes. The API layer decides how
each exception maps to HTTP. That keeps the business rules reusable from a CLI,
a worker or a test.
"""

from typing import Any


class ServiceError(Exception):
    code = "service_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class NotFoundError(ServiceError):
    code = "not_found"

    @classmethod
    def for_resource(cls, resource: str, identifier: object) -> "NotFoundError":
        return cls(
            f"{resource.capitalize()} {identifier} was not found",
            details={"resource": resource, "id": identifier},
        )


class ConflictError(ServiceError):
    code = "conflict"


class PaymentDeclinedError(ServiceError):
    code = "payment_declined"

    def __init__(self, *, order_id: int, reason: str) -> None:
        super().__init__(
            "Payment was declined",
            details={"order_id": order_id, "reason": reason},
        )
        self.order_id = order_id
        self.reason = reason
