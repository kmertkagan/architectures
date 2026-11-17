"""Schema management for the two databases.

The write schema and the read schema are created (and dropped) independently.
Each side registers its own models, so this module never imports a model class
from either side: it only asks the two declarative bases to materialize the
metadata their own models registered.
"""

from __future__ import annotations

from sqlalchemy import Engine


def create_write_schema(engine: Engine) -> None:
    from app.write.database import WriteBase, register_models

    register_models()
    WriteBase.metadata.create_all(bind=engine)


def drop_write_schema(engine: Engine) -> None:
    from app.write.database import WriteBase, register_models

    register_models()
    WriteBase.metadata.drop_all(bind=engine)


def create_read_schema(engine: Engine) -> None:
    from app.read.database import ReadBase, register_models

    register_models()
    ReadBase.metadata.create_all(bind=engine)


def drop_read_schema(engine: Engine) -> None:
    from app.read.database import ReadBase, register_models

    register_models()
    ReadBase.metadata.drop_all(bind=engine)


def create_schemas(write_engine: Engine, read_engine: Engine) -> None:
    create_write_schema(write_engine)
    create_read_schema(read_engine)


def drop_schemas(write_engine: Engine, read_engine: Engine) -> None:
    drop_write_schema(write_engine)
    drop_read_schema(read_engine)
