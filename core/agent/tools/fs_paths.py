"""Resolve agent file addresses against trusted project and session roots."""

from __future__ import annotations

import fnmatch
from collections.abc import Iterator
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Protocol

from langchain_core.tools import ToolException

from core.config import LUNA_HOME

SPILL_DIR = "outputs"
HIDDEN_DIRS = frozenset({".runtime"})
RESOURCE_PREFIX = "luna://"


class FileAccessError(ToolException):
    """A path is outside the calling agent's grants."""


def validate_project_root(path: Path, home: Path | None = None) -> Path:
    root = path.expanduser().resolve()
    if not root.is_dir() or root.is_relative_to((home or LUNA_HOME).resolve()):
        raise FileAccessError(f"Invalid external project directory: {path}")
    return root


def _safe_join(root: Path, rel: str) -> Path:
    if not rel.strip() or "\x00" in rel:
        raise FileAccessError(f"Invalid path: {rel!r}")
    rel = rel.replace("\\", "/")
    path = PurePosixPath(rel)
    if path.is_absolute() or PureWindowsPath(rel).drive or ".." in path.parts:
        raise FileAccessError(f"Path outside working zone: {rel!r}")
    base = root.resolve()
    try:
        target = base.joinpath(*path.parts).resolve()
    except (OSError, RuntimeError) as exc:
        raise FileAccessError(f"Cannot resolve path: {rel!r}") from exc
    if not target.is_relative_to(base) or target.is_relative_to(base / ".runtime"):
        raise FileAccessError(f"Path outside working zone: {rel!r}")
    return target


def session_directory(session_root: Path, rel: str) -> Path:
    """A designated service directory must never be redirected by a symlink."""
    expected = session_root.resolve() / rel
    if expected.resolve() != expected:
        raise FileAccessError(f"Invalid session resource directory: {rel!r}")
    return expected


class ZoneContext(Protocol):
    agent_scope: str
    workspace_path: Path
    session_root: Path
    subagent_path: Path | None


class PathScope:
    def __init__(
        self,
        *,
        agent_scope: str,
        workspace_path: Path,
        session_root: Path,
        subagent_path: Path | None = None,
        home: Path | None = None,
    ) -> None:
        if agent_scope not in ("main", "subagent"):
            raise ValueError(f"Unknown agent scope: {agent_scope!r}")
        if agent_scope == "subagent" and subagent_path is None:
            raise ValueError("A subagent requires its own working directory")
        self.agent_scope = agent_scope
        self.session_root = session_root.resolve()
        self.workspace_path = workspace_path.resolve()
        self.zone = subagent_path.resolve() if subagent_path else self.workspace_path
        self.home = (home or LUNA_HOME).resolve()
        self.managed = (workspace_path.parent.resolve() / workspace_path.name) == (
            self.session_root / "workspace"
        )
        if self.managed:
            session_directory(self.session_root, "workspace")
        if subagent_path:
            if subagent_path.parent.resolve() != self.session_root / "subagents":
                raise FileAccessError("Invalid subagent directory")
            session_directory(self.session_root, f"subagents/{subagent_path.name}")

    @classmethod
    def from_context(cls, context: ZoneContext) -> PathScope:
        return cls(
            agent_scope=context.agent_scope,
            workspace_path=context.workspace_path,
            session_root=context.session_root,
            subagent_path=context.subagent_path,
        )

    @property
    def spill_dir(self) -> Path:
        owner = "main" if self.agent_scope == "main" else f"subagents/{self.zone.name}"
        return session_directory(self.session_root, f"{SPILL_DIR}/{owner}")

    def resolve_read(self, rel: str) -> Path:
        if not rel.startswith(RESOURCE_PREFIX):
            return self._ordinary(self.zone, rel)
        parts = rel.removeprefix(RESOURCE_PREFIX).split("/")
        kind, name = parts[0], "/".join(parts[1:])
        if kind == "workspace" and self.agent_scope == "subagent":
            return self._ordinary(self.workspace_path, name or ".")
        if kind == "attachments":
            root = session_directory(self.session_root, "attachments")
        elif kind == "outputs":
            root = self.spill_dir
        elif kind == "subagents" and self.agent_scope == "main":
            if len(parts) < 4 or parts[2] != "artifacts":
                raise FileAccessError("Expected a subagent artifact address")
            uid = parts[1]
            if not uid.isalnum():
                raise FileAccessError("Invalid subagent identity")
            root = session_directory(self.session_root, f"subagents/{uid}/artifacts")
            name = "/".join(parts[3:])
        else:
            raise FileAccessError(f"Unknown or unavailable resource: {rel!r}")
        return _safe_join(root, name)

    def _ordinary(self, root: Path, rel: str) -> Path:
        target = _safe_join(root, rel)
        if root == self.workspace_path and not self.managed:
            if target.is_relative_to(self.home):
                raise FileAccessError("The LUNA home directory is reserved")
            if self.home.is_relative_to(root):
                current = root
                for segment in PurePosixPath(rel.replace("\\", "/")).parts:
                    current = current / segment
                    if current.resolve().is_relative_to(self.home):
                        raise FileAccessError("The LUNA home directory is reserved")
        return target

    def resolve_write(self, rel: str) -> Path:
        if rel.startswith(RESOURCE_PREFIX):
            raise FileAccessError(f"Read-only resource: {rel!r}")
        target = self._ordinary(self.zone, rel)
        if self.home.is_relative_to(target):
            raise FileAccessError("Mutation would affect the LUNA home directory")
        return target

    def resolve_removal(self, rel: str) -> Path:
        """Remove only the named entry, never a zone root or a redirected target."""
        target = self.resolve_write(rel)
        if target == self.zone:
            raise FileAccessError("Cannot remove the working zone root")
        if target != self.zone / rel.replace("\\", "/"):
            raise FileAccessError(f"Cannot remove through a link: {rel!r}")
        return target

    def entries(self, address: str) -> Iterator[Path]:
        """Visible children, ordered with directories first."""
        root = self.resolve_read(address)
        children = []
        for child in root.iterdir():
            if child.name in HIDDEN_DIRS:
                continue
            try:
                self.resolve_read(f"{address.rstrip('/')}/{child.name}")
            except FileAccessError:
                continue
            children.append(child)
        yield from sorted(children, key=lambda p: (not p.is_dir(), p.name))

    def files(self, address: str, pattern: str) -> Iterator[Path]:
        """Walk authorized entries, pruning before recursion and avoiding linked directories."""
        segments = PurePosixPath(pattern).parts
        if ".." in segments:
            return
        if not segments or PureWindowsPath(pattern).anchor:
            raise FileAccessError(f"Invalid glob: {pattern!r}")

        def matching(current: str, remaining: tuple[str, ...]) -> Iterator[Path]:
            first, *tail = remaining
            if first == "**" and tail:
                yield from matching(current, tuple(tail))
            for entry in self.entries(current):
                child = f"{current.rstrip('/')}/{entry.name}"
                if first == "**":
                    if entry.is_dir() and not entry.is_symlink():
                        yield from matching(child, remaining)
                    elif not tail and entry.is_file():
                        yield entry
                elif fnmatch.fnmatch(entry.name, first):
                    if tail and entry.is_dir() and not entry.is_symlink():
                        yield from matching(child, tuple(tail))
                    elif not tail and entry.is_file():
                        yield entry

        yield from matching(address, segments)
