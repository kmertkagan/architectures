"""Small application-level value types shared by use cases."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class PageResult(Generic[T]):
    """One page of results plus the total count before pagination."""

    items: list[T]
    total: int
