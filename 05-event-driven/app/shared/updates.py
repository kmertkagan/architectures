"""A sentinel for PATCH semantics.

``UNSET`` lets a module service distinguish "the client did not send this
field" from "the client sent null". It is framework-free, so the HTTP schemas
translate their ``model_fields_set`` into it at the edge.
"""

from __future__ import annotations

from typing import Final


class UnsetType:
    __slots__ = ()

    def __repr__(self) -> str:
        return "UNSET"


UNSET: Final = UnsetType()
