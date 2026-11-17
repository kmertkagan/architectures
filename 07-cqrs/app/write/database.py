"""The write database's declarative base.

The write model is deliberately separate from the read model: a different base,
a different engine, a different lifecycle. ``WriteBase.metadata.create_all``
can only ever create ``write_*`` tables.
"""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class WriteBase(DeclarativeBase):
    """Declarative base shared by the write-side tables."""


def register_models() -> None:
    """Import the write models so their tables join ``WriteBase.metadata``.

    Importing them from inside this side keeps the registration detail private
    to the write side; the schema helper only asks each side to register itself.
    """
    from app.write import models as _write_models  # noqa: F401
