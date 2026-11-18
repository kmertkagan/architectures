"""Recovery CLI for durable checkout sagas.

Run ``python -m app.recover`` after a simulated crash (``SAGA_PAUSE_AFTER``)
or a process death. It is deliberately a separate process: recovery reads only
the durable saga rows, never the memory of the request that was interrupted.
"""

from __future__ import annotations

from app.composition import Application, build_application
from app.config import get_settings


def main(application: Application | None = None) -> None:
    if application is None:
        application = build_application(get_settings())
    application.initialize()
    count = application.recover_sagas()
    print(f"Recovered {count} saga(s).")


if __name__ == "__main__":
    main()
