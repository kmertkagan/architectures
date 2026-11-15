"""Schema registration at the application edge.

Each module owns its tables, but SQLAlchemy needs all model classes imported
before ``Base.metadata.create_all`` can see them. This module is the single
place that assembles the metadata; ``app.shared`` stays unaware of modules.
"""

from __future__ import annotations

from sqlalchemy import Engine

from app.shared.database import Base


def register_models() -> None:
    """Import every module's models so they attach to ``Base.metadata``."""
    from app.modules.catalog import models as _catalog  # noqa: F401
    from app.modules.customers import models as _customers  # noqa: F401
    from app.modules.notifications import models as _notifications  # noqa: F401
    from app.modules.ordering import models as _ordering  # noqa: F401


def create_schema(engine: Engine) -> None:
    register_models()
    Base.metadata.create_all(bind=engine)


def drop_schema(engine: Engine) -> None:
    register_models()
    Base.metadata.drop_all(bind=engine)
