"""Request-scoped wiring for the ordering routers.

The session dependency owns the local transaction: commit on success, rollback
on any exception. Post-commit hooks run only after a successful commit, which
is how the simulated e-mail stays outside the order transaction.
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from ordering_service.clock import Clock
from ordering_service.hooks import AfterCommit
from ordering_service.remotes import Remotes
from ordering_service.repository import CartRepository, OrderRepository
from ordering_service.service import OrderingService


def get_hooks(request: Request) -> AfterCommit:
    hooks = getattr(request.state, "after_commit", None)
    if hooks is None:
        hooks = AfterCommit()
        request.state.after_commit = hooks
    return hooks


def get_session(request: Request) -> Iterator[Session]:
    hooks = get_hooks(request)
    session = request.app.state.session_factory()
    try:
        yield session
        session.commit()
        hooks.run()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_clock(request: Request) -> Clock:
    return request.app.state.clock


def get_remotes(request: Request) -> Remotes:
    return request.app.state.remotes


def get_service(
    session: Session = Depends(get_session),
    hooks: AfterCommit = Depends(get_hooks),
    clock: Clock = Depends(get_clock),
    remotes: Remotes = Depends(get_remotes),
) -> OrderingService:
    return OrderingService(
        carts=CartRepository(session),
        orders=OrderRepository(session),
        remotes=remotes,
        hooks=hooks,
        clock=clock,
    )
