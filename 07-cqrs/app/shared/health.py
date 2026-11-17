"""The health probe port used by the operational edge."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class HealthProbe(Protocol):
    def check(self) -> bool: ...
