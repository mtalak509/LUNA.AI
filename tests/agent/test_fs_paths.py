"""
Unit-тесты шага 3.1: PathScope — резолвер путей файловых тулов + изоляция зон.

Без сети и LLM. Зоны — реальные temp-каталоги (tmp_path); проверяем, что относительный
путь резолвится в свою зону и что любой побег (traversal/symlink/абсолют/.runtime) и
нарушение RO-вида отбиваются доменной FileAccessError.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from core.agent.tools.fs_paths import FileAccessError, PathScope, _safe_join


@pytest.fixture()
def zones(tmp_path: Path) -> tuple[Path, Path]:
    """Готовые зоны на диске: (workspace, subagent)."""
    workspace = tmp_path / "session" / "workspace"
    subagent = tmp_path / "session" / "subagents" / "abc123"
    (workspace / "notes").mkdir(parents=True)
    (workspace / ".runtime").mkdir()
    (subagent / "notes").mkdir(parents=True)
    (subagent / ".runtime").mkdir()
    return workspace, subagent


# --- _safe_join: ядро безопасности ---------------------------------------------------


def test_safe_join_normal_path(zones: tuple[Path, Path]) -> None:
    workspace, _ = zones
    assert _safe_join(workspace, "notes/a.md") == (workspace / "notes" / "a.md").resolve()


def test_safe_join_dot_is_zone_root(zones: tuple[Path, Path]) -> None:
    workspace, _ = zones
    assert _safe_join(workspace, ".") == workspace.resolve()


@pytest.mark.parametrize("bad", ["", "   ", "\t"])
def test_safe_join_empty_rejected(zones: tuple[Path, Path], bad: str) -> None:
    workspace, _ = zones
    with pytest.raises(FileAccessError):
        _safe_join(workspace, bad)


@pytest.mark.parametrize("bad", ["/etc/passwd", "/", "/session/workspace/notes/a.md"])
def test_safe_join_absolute_rejected(zones: tuple[Path, Path], bad: str) -> None:
    workspace, _ = zones
    with pytest.raises(FileAccessError):
        _safe_join(workspace, bad)


@pytest.mark.parametrize("bad", ["../outside.txt", "notes/../../escape.txt", "../../.."])
def test_safe_join_traversal_rejected(zones: tuple[Path, Path], bad: str) -> None:
    workspace, _ = zones
    with pytest.raises(FileAccessError):
        _safe_join(workspace, bad)


def test_safe_join_runtime_blocked_direct(zones: tuple[Path, Path]) -> None:
    workspace, _ = zones
    with pytest.raises(FileAccessError):
        _safe_join(workspace, ".runtime/messages.jsonl")


def test_safe_join_runtime_blocked_via_traversal(zones: tuple[Path, Path]) -> None:
    """Хитрый кейс: первый сегмент не .runtime, но после нормализации путь ведёт в .runtime."""
    workspace, _ = zones
    with pytest.raises(FileAccessError):
        _safe_join(workspace, "notes/../.runtime/messages.jsonl")


def test_safe_join_nested_dot_runtime_allowed(zones: tuple[Path, Path]) -> None:
    """Блокируется только .runtime В КОРНЕ зоны; одноимённая вложенная папка — обычный файл."""
    workspace, _ = zones
    target = _safe_join(workspace, "notes/.runtime/x.md")
    assert target == (workspace / "notes" / ".runtime" / "x.md").resolve()


def test_safe_join_symlink_escape_rejected(zones: tuple[Path, Path], tmp_path: Path) -> None:
    """Симлинк, ведущий за пределы зоны, отбивается (resolve() следует по ссылке)."""
    workspace, _ = zones
    secret = tmp_path / "secret"
    secret.mkdir()
    (secret / "leak.txt").write_text("x", encoding="utf-8")
    try:
        os.symlink(secret, workspace / "link")
    except (OSError, NotImplementedError):
        pytest.skip("symlink недоступен (нет привилегий / ОС)")
    with pytest.raises(FileAccessError):
        _safe_join(workspace, "link/leak.txt")


# --- PathScope: конструктор ----------------------------------------------------------


def test_scope_rejects_unknown_agent_scope(zones: tuple[Path, Path]) -> None:
    workspace, _ = zones
    with pytest.raises(ValueError):
        PathScope(agent_scope="root", workspace_path=workspace, session_root=workspace.parent)


def test_scope_subagent_requires_subagent_path(zones: tuple[Path, Path]) -> None:
    workspace, _ = zones
    with pytest.raises(ValueError):
        PathScope(agent_scope="subagent", workspace_path=workspace, session_root=workspace.parent)


# --- PathScope: MainAgent ------------------------------------------------------------


def test_main_write_and_read_resolve_to_workspace(zones: tuple[Path, Path]) -> None:
    workspace, _ = zones
    scope = PathScope(agent_scope="main", workspace_path=workspace, session_root=workspace.parent)
    expected = (workspace / "notes" / "a.md").resolve()
    assert scope.resolve_write("notes/a.md") == expected
    assert scope.resolve_read("notes/a.md") == expected


def test_main_runtime_blocked_both_directions(zones: tuple[Path, Path]) -> None:
    workspace, _ = zones
    scope = PathScope(agent_scope="main", workspace_path=workspace, session_root=workspace.parent)
    with pytest.raises(FileAccessError):
        scope.resolve_write(".runtime/messages.jsonl")
    with pytest.raises(FileAccessError):
        scope.resolve_read(".runtime/messages.jsonl")


def test_main_can_read_only_published_artifacts(zones: tuple[Path, Path]) -> None:
    workspace, zone = zones
    scope = PathScope(agent_scope="main", workspace_path=workspace, session_root=workspace.parent)
    assert (
        scope.resolve_read("luna://subagents/abc123/artifacts/report") == zone / "artifacts/report"
    )
    for address in (
        "luna://subagents/abc123/notes/report",
        "luna://subagents/abc123/artifacts/../x",
    ):
        with pytest.raises(FileAccessError):
            scope.resolve_read(address)
    with pytest.raises(FileAccessError):
        scope.resolve_write("luna://subagents/abc123/artifacts/report")


def test_worker_shared_workspace_and_spills(zones: tuple[Path, Path]) -> None:
    workspace, zone = zones
    scope = PathScope(
        agent_scope="subagent",
        workspace_path=workspace,
        session_root=workspace.parent,
        subagent_path=zone,
    )
    assert scope.resolve_read("luna://workspace/report") == workspace / "report"
    assert scope.resolve_write("workspace/report") == zone / "workspace/report"
    assert scope.resolve_write("artifacts/result") == zone / "artifacts/result"
    assert scope.resolve_read("luna://outputs/o") == workspace.parent / "outputs/subagents/abc123/o"
    for address in ("luna://workspace/report", "luna://outputs/o"):
        with pytest.raises(FileAccessError):
            scope.resolve_write(address)
    with pytest.raises(FileAccessError):
        scope.resolve_read("luna://subagents/xyz/artifacts/f")
