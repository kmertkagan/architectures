"""Customer entity."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.core.domain.exceptions import ValidationError
from app.core.domain.value_objects import Email


@dataclass(slots=True)
class Customer:
    id: int | None
    name: str
    email: Email
    phone: str | None
    created_at: datetime
    updated_at: datetime

    def rename(self, name: str, now: datetime) -> None:
        if len(name.strip()) < 2:
            raise ValidationError(
                "Name must contain at least two characters",
                details={"field": "name"},
            )
        self.name = name.strip()
        self.touch(now)

    def change_email(self, email: Email, now: datetime) -> None:
        self.email = email
        self.touch(now)

    def change_phone(self, phone: str | None, now: datetime) -> None:
        self.phone = phone or None
        self.touch(now)

    def touch(self, now: datetime) -> None:
        self.updated_at = now
