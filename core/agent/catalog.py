"""Filesystem catalog of persisted conversations."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict, Unpack

from core.agent.tools.fs_paths import FileAccessError, validate_project_root
from core.config import ModelBinding, load_settings, require_default

_ID = re.compile(r"[0-9a-f]{32}")
_LEGACY = "luna.session.v1"
_FORMAT = "luna.session.v2"


def now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class SessionRecord:
    session_id: str
    profile: str
    project: str | None
    created_at: str
    last_activity: str
    permission_mode: str = "act"
    decision_mode: str = "confirm"
    revision: int = 0
    turn_status: str = "idle"
    turn_id: str | None = None
    model_binding: ModelBinding | None = None


@dataclass(frozen=True)
class CatalogEntry(SessionRecord):
    root: Path = Path()

    @property
    def workspace(self) -> Path:
        return Path(self.project) if self.project is not None else self.root / "workspace"


class RecordChanges(TypedDict, total=False):
    permission_mode: str
    decision_mode: str
    turn_status: str
    turn_id: str
    project: str


class Catalog:
    def __init__(self, root: Path) -> None:
        self.root = root.absolute()

    def validate_project(self, path: Path) -> Path:
        try:
            return validate_project_root(path, self.root.parent)
        except FileAccessError as exc:
            raise ValueError(str(exc)) from exc

    def read(self, session_id: str) -> CatalogEntry:
        if not _ID.fullmatch(session_id):
            raise KeyError(session_id)
        root = self.root / session_id
        path = root / "session.json"
        if root.is_symlink() or path.is_symlink():
            raise KeyError(session_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            version = data.pop("format")
            if data["session_id"] != session_id:
                raise ValueError
            if version == _FORMAT:
                data["model_binding"] = ModelBinding.model_validate(data["model_binding"])
            elif version != _LEGACY or "model_binding" in data:
                raise ValueError
            record = CatalogEntry(**data, root=root)
            if record.project is not None and not Path(record.project).is_absolute():
                raise ValueError
            if not isinstance(record.revision, int) or not isinstance(record.last_activity, str):
                raise ValueError
        except (OSError, UnicodeError, TypeError, ValueError, KeyError, AttributeError):
            raise KeyError(session_id) from None
        return record

    def list(self, project: Path | None = None) -> list[CatalogEntry]:
        if not self.root.exists():
            return []
        canonical = project.resolve() if project is not None else None
        result = []
        for child in self.root.iterdir():
            try:
                entry = self.read(child.name)
            except KeyError:
                continue
            if canonical is None or (entry.project and Path(entry.project) == canonical):
                result.append(entry)
        return sorted(result, key=lambda item: (item.last_activity, item.session_id), reverse=True)

    @staticmethod
    def _write(root: Path, record: SessionRecord) -> None:
        data = asdict(record)
        data.pop("root", None)
        version = _FORMAT
        if record.model_binding is None:
            version = _LEGACY
            del data["model_binding"]
        else:
            data["model_binding"] = record.model_binding.model_dump(mode="json")
        fd, filename = tempfile.mkstemp(dir=root)
        temp = Path(filename)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(dict(format=version, **data), stream)
                stream.flush()
                os.fsync(stream.fileno())
            temp.replace(root / "session.json")
        finally:
            temp.unlink(missing_ok=True)

    def create(
        self,
        profile: str,
        project: Path | None = None,
        *,
        permission_mode: str = "act",
        decision_mode: str = "confirm",
        model_binding: ModelBinding | None = None,
    ) -> CatalogEntry:
        with self.creating(
            profile,
            project,
            permission_mode=permission_mode,
            decision_mode=decision_mode,
            model_binding=model_binding,
        ) as entry:
            session_id = entry.session_id
        return replace(entry, root=self.root / session_id)

    @contextmanager
    def creating(
        self,
        profile: str,
        project: Path | None = None,
        *,
        permission_mode: str = "act",
        decision_mode: str = "confirm",
        model_binding: ModelBinding | None = None,
    ) -> Iterator[CatalogEntry]:
        """Publish the complete session after successful initialization of its staging area."""
        binding = str(self.validate_project(project)) if project is not None else None
        if model_binding is None:
            model_binding = require_default(load_settings(self.root.parent))
        else:
            model_binding = ModelBinding.model_validate(model_binding)
        session_id = uuid.uuid4().hex
        root = self.root / session_id
        self.root.mkdir(parents=True, exist_ok=True)
        if root.exists() or root.is_symlink():
            raise FileExistsError(root)
        staging = Path(tempfile.mkdtemp(prefix=".creating-", dir=self.root))
        timestamp = now()
        entry = CatalogEntry(
            session_id,
            profile,
            binding,
            timestamp,
            timestamp,
            permission_mode,
            decision_mode,
            model_binding=model_binding,
            root=staging,
        )
        try:
            if binding is None:
                entry.workspace.mkdir()
            yield entry
            self._write(staging, entry)
            staging.rename(root)
        except BaseException:
            shutil.rmtree(staging)
            raise

    def update(self, entry: CatalogEntry, **changes: Unpack[RecordChanges]) -> CatalogEntry:
        updated = replace(entry, **changes, revision=entry.revision + 1, last_activity=now())
        self._write(entry.root, updated)
        return updated

    def rebind(self, session_id: str, project: Path) -> CatalogEntry:
        record = self.read(session_id)
        if record.project is None:
            raise ValueError("A managed workspace has no external project binding")
        return self.update(record, project=str(self.validate_project(project)))

    def delete(self, session_id: str) -> None:
        entry = self.read(session_id)
        tomb = self.root / f".deleting-{session_id}"
        entry.root.rename(tomb)
        shutil.rmtree(tomb)


def cleanup_legacy(home: Path) -> None:
    """Retire only identifiable old session layouts after old writers have stopped."""
    sessions = home / "sessions"
    candidates: list[Path] = []
    if sessions.is_dir() and not sessions.is_symlink():
        candidates.extend(p for p in sessions.iterdir() if _ID.fullmatch(p.name))
    if not (home / "cli").is_symlink():
        candidates.append(home / "cli" / "dev")
    for root in candidates:
        if (
            root.is_symlink()
            or (root / "session.json").exists()
            or (root / "session.json").is_symlink()
        ):
            continue
        if (root / "workspace").is_dir() and not (root / "workspace").is_symlink():
            # Rename before traversal so a partial removal is identifiable on restart.
            try:
                root.rename(root.with_name(".legacy-" + root.name))
            except FileNotFoundError:
                continue
    for parent, pattern in ((sessions, r"\.legacy-[0-9a-f]{32}"), (home / "cli", r"\.legacy-dev")):
        if parent.is_dir() and not parent.is_symlink():
            for tomb in parent.iterdir():
                if re.fullmatch(pattern, tomb.name) and tomb.is_dir() and not tomb.is_symlink():
                    shutil.rmtree(tomb)
