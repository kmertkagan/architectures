"""FastAPI dependency wiring for the CQRS edge.

The command dependency opens one write transaction and guarantees rollback and
cleanup. The mutation route calls ``scope.commit_and_project()`` explicitly:
doing it inside the endpoint (rather than in the dependency teardown) means a
projection failure is raised while the endpoint is still executing and can be
translated into a 503 instead of an opaque "response already started" error.

The query dependency opens a read-only session and never commits. Keeping the
two scopes separate is what makes the API half of CQRS visible.
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request

from app.composition import Application, CommandScope, QueryScope


def get_application(request: Request) -> Application:
    return request.app.state.application


def get_commands(
    application: Application = Depends(get_application),
) -> Iterator[CommandScope]:
    """One write transaction per command request, with rollback on failure.

    The route finishes the unit of work by calling ``commit_and_project()``.
    This dependency still owns rollback and cleanup, so a forgotten commit
    cannot leak a half-finished transaction into the next request.
    """
    scope = application.commands()
    try:
        yield scope
    except Exception:
        scope.rollback()
        raise
    finally:
        scope.close()


def get_queries(
    application: Application = Depends(get_application),
) -> Iterator[QueryScope]:
    """One read-only session per query request."""
    scope = application.queries()
    try:
        yield scope
    finally:
        scope.close()
