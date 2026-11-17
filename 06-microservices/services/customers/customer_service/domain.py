"""Customer entity and its invariants.

The service owns this domain and no other service imports it. The HTTP API is
the only published interface.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from customer_service.errors import ValidationError

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True, slots=True)
class Email:
    value: str

    def __post_init__(self) -> None:
        normalized = self.value.strip().lower()
        if not _EMAIL_PATTERN.match(normalized):
            raise ValidationError(
                "Email address is not valid", details={"email": self.value}
            )
        object.__setattr__(self, "value", normalized)

    def __str__(self) -> str:
        return self.value


@dataclass(slots=True)
class Customer:
    id: int | None
    name: str
    email: Email
    phone: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def create(
        cls,
        *,
        name: str,
        email: Email,
        phone: str | None,
        now: datetime,
    ) -> "Customer":
        normalized = name.strip()
        if len(normalized) < 2:
            raise ValidationError(
                "Name must contain at least two characters",
                details={"field": "name"},
            )
        return cls(
            id=None,
            name=normalized,
            email=email,
            phone=phone or None,
            created_at=now,
            updated_at=now,
        )

    def rename(self, name: str, now: datetime) -> None:
        normalized = name.strip()
        if len(normalized) < 2:
            raise ValidationError(
                "Name must contain at least two characters",
                details={"field": "name"},
            )
        self.name = normalized
        self.touch(now)

    def change_email(self, email: Email, now: datetime) -> None:
        self.email = email
        self.touch(now)

    def change_phone(self, phone: str | None, now: datetime) -> None:
        self.phone = phone or None
        self.touch(now)

    def touch(self, now: datetime) -> None:
        self.updated_at = now
