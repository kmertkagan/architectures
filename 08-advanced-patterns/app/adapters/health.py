"""Database health probe adapter."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker


class DatabaseHealthProbe:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def check(self) -> bool:
        with self.session_factory() as session:
            session.execute(text("SELECT 1"))
        return True
