"""The read database's declarative base.

A separate base and a separate engine make the isolation structural:
``ReadBase.metadata.create_all`` can only create ``read_*`` tables, and the
query side can be deployed against a different database without touching the
write model.
"""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class ReadBase(DeclarativeBase):
    """Declarative base shared by the read-side tables."""


def register_models() -> None:
    """Import the read models so their tables join ``ReadBase.metadata``."""
    from app.read import models as _read_models  # noqa: F401
