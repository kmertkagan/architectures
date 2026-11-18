"""Schema registration at the application edge.

Each module owns its business tables, and the advanced-patterns infrastructure
owns its own tables. SQLAlchemy needs every model class imported before
``Base.metadata.create_all`` can see them, so this module is the single place
that assembles the metadata.
"""

from __future__ import annotations

from sqlalchemy import Engine

from app.shared.database import Base


def register_models() -> None:
    """Import every persistence model so it attaches to ``Base.metadata``."""
    from app.idempotency import models as _idempotency  # noqa: F401
    from app.messaging import models as _messaging  # noqa: F401
    from app.modules.catalog import models as _catalog  # noqa: F401
    from app.modules.customers import models as _customers  # noqa: F401
    from app.modules.notifications import models as _notifications  # noqa: F401
    from app.modules.ordering import models as _ordering  # noqa: F401
    from app.outbox import models as _outbox  # noqa: F401
    from app.saga import models as _saga  # noqa: F401


def create_schema(engine: Engine) -> None:
    register_models()
    Base.metadata.create_all(bind=engine)


def drop_schema(engine: Engine) -> None:
    register_models()
    Base.metadata.drop_all(bind=engine)
