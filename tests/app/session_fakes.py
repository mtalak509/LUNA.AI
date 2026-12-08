"""Catalog view of fake HTTP sessions for transport-only tests."""

from contextlib import contextmanager
from pathlib import Path

from core.agent.catalog import CatalogEntry
from core.agent.ownership import SessionBusy


class CatalogView:
    root: Path

    @property
    def ownership(self):
        return self

    def observe(self, session_id):
        session = self.sessions[session_id]
        return CatalogEntry(
            session_id,
            session.profile,
            None,
            "t0",
            "t0",
            root=self.root / session_id,
            turn_status="running" if session.is_busy else "idle",
        )

    @contextmanager
    def attachment_mutation(self, session_id):
        if self.sessions[session_id].is_busy:
            raise SessionBusy("Session is busy")
        yield
