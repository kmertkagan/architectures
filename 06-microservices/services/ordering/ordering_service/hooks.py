"""Collect side effects that may run only after the local commit.

Checkout commits an order and then wants to send a simulated e-mail. If the
e-mail call ran before the commit, a rollback would leave a message about an
order that never existed. If the commit fails, the hooks are never run.

This is the smallest possible version of the "publish after commit" rule. It is
not an outbox: a process crash between commit and hook loses the message, which
is exactly the gap Phase 8 closes.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

logger = logging.getLogger(__name__)


class AfterCommit:
    def __init__(self) -> None:
        self._actions: list[Callable[[], None]] = []

    def add(self, action: Callable[[], None]) -> None:
        self._actions.append(action)

    def run(self) -> None:
        actions, self._actions = self._actions, []
        for action in actions:
            try:
                action()
            except Exception:  # noqa: BLE001 - a side effect must not fail the request
                logger.exception("Post-commit side effect failed")
