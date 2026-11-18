"""FastAPI dependency wiring for the advanced-patterns monolith.

The request scope owns the transaction boundary. Routers receive contracts,
never services or repositories. A successful request stages its integration
events in the outbox, commits both, then drains the outbox; an exception rolls
the shared session back before the error handler builds a response.
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request

from app.composition import AppScope, Application


def get_application(request: Request) -> Application:
    return request.app.state.application


def get_scope(
    application: Application = Depends(get_application),
) -> Iterator[AppScope]:
    """One session, one transaction and one outbox writer per request.

    ``scope.commit`` inserts collected events into ``outbox_messages`` before
    the shared commit, then optionally runs the relay. Saga steps may commit
    earlier; their on-commit hook uses the very same outbox path.
    """
    scope = application.scope()
    try:
        yield scope
        scope.commit()
    except Exception:
        scope.rollback()
        raise
    finally:
        scope.close()
