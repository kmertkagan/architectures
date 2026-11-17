"""Schema lifecycle for the customers database."""

from __future__ import annotations

from sqlalchemy import Engine

from customer_service.database import Base
from customer_service import models as _models  # noqa: F401


def create_schema(engine: Engine) -> None:
    Base.metadata.create_all(bind=engine)


def drop_schema(engine: Engine) -> None:
    Base.metadata.drop_all(bind=engine)
