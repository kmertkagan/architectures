"""Schema lifecycle for the payments database."""

from __future__ import annotations

from sqlalchemy import Engine

from payment_service.database import Base
from payment_service import models as _models  # noqa: F401


def create_schema(engine: Engine) -> None:
    Base.metadata.create_all(bind=engine)


def drop_schema(engine: Engine) -> None:
    Base.metadata.drop_all(bind=engine)
