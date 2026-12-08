"""Nonblocking, process-owned locks. Lock files keep their identity across deletion."""

from __future__ import annotations

import re
import sys
import uuid
from pathlib import Path
from types import TracebackType

from core.agent.catalog import Catalog, CatalogEntry


class SessionBusy(RuntimeError):
    pass


class Lease:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._stream = path.open("a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                self._stream.seek(0)
                msvcrt.locking(self._stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self._stream.close()
            raise SessionBusy("Session is busy") from exc

    def close(self) -> None:
        self._stream.close()

    def __enter__(self) -> Lease:
        return self

    def __exit__(
        self, typ: type | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()


class Ownership:
    def __init__(self, catalog: Catalog) -> None:
        self.catalog = catalog
        self.locks = catalog.root / ".locks"
        self.instance = uuid.uuid4().hex

    def acquire(self, session_id: str) -> Lease:
        self.catalog.read(session_id)
        guard = Lease(self.locks / session_id / "turn")
        try:
            self.catalog.read(session_id)
        except BaseException:
            guard.close()
            raise
        return guard

    def jobs(self, session_id: str) -> Lease:
        return Lease(self.locks / session_id / ("jobs-" + self.instance))

    def require_idle_jobs(self, session_id: str) -> None:
        for path in (self.locks / session_id).glob("jobs-*"):
            with Lease(path):
                pass

    def observe(self, session_id: str) -> CatalogEntry:
        record = self.catalog.read(session_id)
        if record.turn_status == "running":
            try:
                with self.acquire(session_id):
                    return self.recover(session_id)
            except SessionBusy:
                return self.catalog.read(session_id)
        return record

    def remember_outcome(self, session_id: str, turn_id: str, status: str) -> None:
        """Keep the terminal outcome when replacing session.json fails under the turn lock."""
        (self.locks / session_id / f"{turn_id}.{status}").touch(exist_ok=False)

    def recover(self, session_id: str) -> CatalogEntry:
        record = self.catalog.read(session_id)
        if record.turn_status == "running":
            from core.agent.messages import MessageStore

            MessageStore(record.root).recover_tail()
            if record.turn_id and re.fullmatch(r"turn-[0-9]+", record.turn_id):
                for status in ("completed", "failed", "cancelled"):
                    marker = self.locks / session_id / f"{record.turn_id}.{status}"
                    if marker.is_file():
                        updated = self.catalog.update(record, turn_status=status)
                        marker.unlink(missing_ok=True)
                        return updated
            return self.catalog.update(record, turn_status="interrupted")
        return record
