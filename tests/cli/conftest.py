"""CLI tests with a temporary user catalog and an independent project workspace."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from cli.config import state
from cli.session import ProjectSessions
from core.agent.session import SessionManager
from core.agent.shell.shell_manager import ShellManager


@pytest.fixture
async def client(tmp_path: Path, monkeypatch):
    launch = tmp_path / "project" / "subdir"
    launch.mkdir(parents=True)
    monkeypatch.chdir(launch)

    def factory(root: Path, *, workspace_path=None):
        return SimpleNamespace(agent_config=SimpleNamespace(shell_manager=ShellManager(root)))

    manager = SessionManager(tmp_path / "home/sessions", {"standalone": factory})
    current = ProjectSessions(manager, Path.cwd())
    monkeypatch.setitem(state, "projects", current)
    monkeypatch.setitem(state, "perm", "act")
    monkeypatch.setitem(state, "dec", "accept_all")
    try:
        yield current
    finally:
        await manager.close()
