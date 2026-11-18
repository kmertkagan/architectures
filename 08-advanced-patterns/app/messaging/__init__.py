"""Cross-cutting messaging vocabulary.

This package intentionally keeps the event DTOs and the broker *ports* free of
framework imports. Concrete adapters live in ``memory.py`` and ``rabbitmq.py``;
modules may import ``events`` but never a broker adapter.
"""

from __future__ import annotations

__all__: list[str] = []
