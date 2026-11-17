"""The clock port.

Commands never call ``datetime.now`` directly: tests inject a fixed clock, and
the production adapter returns the real UTC time.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime: ...
