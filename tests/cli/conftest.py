"""CLI tests with a temporary user catalog and an independent project workspace."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from cli.config import state
from cli.session import ProjectSessions
from core.agent.bootstrap import SessionAgent
from core.agent.session import SessionManager
from core.agent.shell.shell_manager import ShellManager
from core.config import SetupDraft, load_settings, save_settings


@pytest.fixture
async def client(tmp_path: Path, monkeypatch):
    launch = tmp_path / "project" / "subdir"
    launch.mkdir(parents=True)
    monkeypatch.chdir(launch)

    home = tmp_path / "home"
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    draft = SetupDraft(load_settings(home))
    draft.edit("ollama")
    draft.use_anonymous()
    draft.select_default("first")
    save_settings(home, draft)

    def factory(root: Path, *, workspace_path=None):
        return SessionAgent(
            SimpleNamespace(shell_manager=ShellManager(root)),
            home / "procedures",
            config_home=home,
            model_binding=None,
        )

    manager = SessionManager(tmp_path / "home/sessions", {"standalone": factory})
    current = ProjectSessions(manager, Path.cwd())
    monkeypatch.setitem(state, "projects", current)
    monkeypatch.setitem(state, "perm", "act")
    monkeypatch.setitem(state, "dec", "accept_all")
    try:
        yield current
    finally:
        await manager.close()


@pytest.fixture(autouse=True)
def offline_updates(monkeypatch):
    monkeypatch.setattr("cli.updates._latest", lambda: None)
