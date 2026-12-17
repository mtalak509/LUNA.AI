"""Offline settings for tests exercising durable sessions."""

from pathlib import Path

import pytest

from core.config import SetupDraft, load_settings, save_settings


@pytest.fixture
def session_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    draft = SetupDraft(load_settings(home))
    draft.edit("ollama")
    draft.use_anonymous()
    draft.select_default("first")
    save_settings(home, draft)
    return home


@pytest.fixture
def session_root(session_home: Path) -> Path:
    root = session_home / "sessions"
    root.mkdir()
    return root
