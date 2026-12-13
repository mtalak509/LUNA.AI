"""User-managed project files and session attachments."""

from __future__ import annotations

import builtins
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from core.agent.tools.fs_paths import FileAccessError, PathScope, _safe_join, session_directory

_logger = logging.getLogger(__name__)

# Upload cap. Bodies are never buffered beyond it — see the read(cap + 1) trick in the route.
MAX_UPLOAD_BYTES = 20 * 1024 * 1024

# The one directory the user's own files go into, relative to session storage.
ATTACHMENTS_DIRNAME = "attachments"


class WorkspaceError(Exception):
    """Base for workspace operation failures. Path violations stay `FileAccessError`."""


class FileConflictError(WorkspaceError):
    """Target already exists and overwrite was not requested."""


class FileTooLargeError(WorkspaceError):
    """Content exceeds `MAX_UPLOAD_BYTES`."""


class FileMissingError(WorkspaceError):
    """No such file."""


@dataclass(frozen=True)
class SavedFile:
    """Path relative to the operation root and size in bytes."""

    path: str
    size: int


@dataclass(frozen=True)
class ListedFile:
    path: str
    size: int
    mtime: datetime


def _listed_file(root: Path, entry: Path) -> ListedFile:
    stat = entry.stat()
    return ListedFile(
        entry.relative_to(root).as_posix(), stat.st_size, datetime.fromtimestamp(stat.st_mtime, UTC)
    )


def list_attachments(session_root: Path) -> list[ListedFile]:
    root = session_directory(session_root, ATTACHMENTS_DIRNAME)
    return sorted(
        (
            _listed_file(root, p)
            for p in root.rglob("*")
            if p.is_file()
            and p.resolve().is_relative_to(root)
            and ".runtime" not in p.relative_to(root).parts
        ),
        key=lambda entry: entry.path,
    )


class WorkspaceManager:
    """The user's file operations on one session's zone, plus the attachments facet.

    Holds no state: every call re-derives paths from the roots it was constructed with.
    """

    def __init__(self, *, workspace_path: Path, session_root: Path) -> None:
        self.scope = PathScope(
            agent_scope="main", workspace_path=workspace_path, session_root=session_root
        )
        self.workspace_path = self.scope.workspace_path
        self.session_root = self.scope.session_root

    # --- the zone: paths relative to workspace/ ---------------------------------------

    def save(self, rel: str, content: bytes, *, overwrite: bool = False) -> SavedFile:
        """Write `content` to `rel` inside the zone, creating parent directories."""
        return self._write(self.resolve(rel), content, overwrite=overwrite, verb="write")

    def delete(self, rel: str) -> None:
        """Delete a file from the zone."""
        self._unlink(self.resolve(rel), verb="delete")

    def open_for_read(self, rel: str) -> Path:
        """Validated absolute path of an existing file — for streaming it to the client."""
        return self._existing_file(self.resolve(rel))

    def list(self) -> list[ListedFile]:
        """Flat listing of the whole zone, `.runtime/` excluded."""
        return sorted(
            (_listed_file(self.workspace_path, p) for p in self.scope.files(".", "**/*")),
            key=lambda entry: entry.path,
        )

    def resolve(self, rel: str) -> Path:
        return self.scope.resolve_write(self._normalize(rel))

    # --- attachments: the same operations pinned to attachments/ -----------------------

    @property
    def attachments_root(self) -> Path:
        return session_directory(self.session_root, ATTACHMENTS_DIRNAME)

    def attach(self, rel: str, content: bytes, *, overwrite: bool = False) -> SavedFile:
        """Write `content` as an attachment. `rel` is relative to `attachments/`."""
        return self._write(
            self.resolve_attachment(rel), content, overwrite=overwrite, verb="attach"
        )

    def attach_from_host(
        self, source: Path, rel: str | None = None, *, overwrite: bool = False
    ) -> SavedFile:
        """Copy a file from the host filesystem into `attachments/` (the CLI `/attach`).

        `rel` defaults to the source file name.
        """
        source = Path(source).expanduser().resolve()
        if source.is_relative_to(self.scope.home) and not (
            self.scope.managed and source.is_relative_to(self.workspace_path)
        ):
            raise FileAccessError("The LUNA home directory is reserved")
        if not source.is_file():
            raise FileMissingError(f"No such file: {source}")
        # Checked against `stat`, so an oversized file is never read into memory.
        if source.stat().st_size > MAX_UPLOAD_BYTES:
            raise FileTooLargeError(f"File exceeds {MAX_UPLOAD_BYTES} bytes")
        return self.attach(rel or source.name, source.read_bytes(), overwrite=overwrite)

    def delete_attachment(self, rel: str) -> None:
        self._unlink(self.resolve_attachment(rel), verb="detach")

    def open_attachment(self, rel: str) -> Path:
        return self._existing_file(self.resolve_attachment(rel))

    def list_attachments(self) -> builtins.list[ListedFile]:
        return list_attachments(self.session_root)

    def resolve_attachment(self, rel: str) -> Path:
        return _safe_join(self.attachments_root, self._normalize(rel))

    def _normalize(self, rel: str) -> str:
        normalized = rel.replace("\\", "/").strip()
        name = PurePosixPath(normalized).name
        if not name or name.startswith("."):
            raise FileAccessError(f"Invalid file name: {rel!r}")
        return normalized

    def _write(self, target: Path, content: bytes, *, overwrite: bool, verb: str) -> SavedFile:
        if len(content) > MAX_UPLOAD_BYTES:
            raise FileTooLargeError(f"File exceeds {MAX_UPLOAD_BYTES} bytes")
        if target.exists() and not overwrite:
            raise FileConflictError(f"File already exists: {self._relative(target)!r}")

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        rel = self._relative(target)
        _logger.info("%s %s (%d bytes)", verb, rel, len(content))
        return SavedFile(path=rel, size=len(content))

    def _unlink(self, target: Path, *, verb: str) -> None:
        self._existing_file(target).unlink()
        _logger.info("%s %s", verb, self._relative(target))

    def _existing_file(self, target: Path) -> Path:
        if not target.is_file():
            raise FileMissingError(f"File not found: {self._relative(target)!r}")
        return target

    def _relative(self, target: Path) -> str:
        root = (
            self.attachments_root
            if target.is_relative_to(self.attachments_root)
            else self.workspace_path
        )
        return target.relative_to(root).as_posix()
