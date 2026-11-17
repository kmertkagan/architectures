"""Operational tool: rebuild the read database from the write database.

Run it from the phase directory::

    python -m app.rebuild

The command drops and recreates every ``read_*`` table, then replays the
current state of every write aggregate through the same projector used by the
application. It is intentionally idempotent: running it twice produces the same
read model. This is the recovery path when projections were disabled, a
projection failed after commit, or a new read view is added to the code.
"""

from __future__ import annotations

from app.composition import build_application
from app.config import get_settings


def main() -> None:
    settings = get_settings()
    application = build_application(settings)
    # A rebuild must also work on a machine that has never started the API.
    # initialize() is idempotent for existing tables and creates the write
    # schema first, because that is the source the replay reads from.
    application.initialize()
    count = application.rebuild_read_model()
    print(
        f"Rebuilt read model from {count} write aggregate(s).\n"
        f"  write: {settings.write_database_url}\n"
        f"  read:  {settings.read_database_url}"
    )


if __name__ == "__main__":
    main()
