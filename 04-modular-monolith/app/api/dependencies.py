"""FastAPI dependency wiring for the modular monolith.

The request scope is the transaction boundary. Routers receive contracts, never
services. A successful request commits once; an exception rolls the shared
session back before the error handler builds a response.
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
    """One session and one transaction for the whole request.

    Every module in the request shares this scope, so the order, its stock
    reservations and its notification either all commit or all roll back.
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
