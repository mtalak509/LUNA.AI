"""CLI input: completion of slash commands, their arguments and `@` workspace paths."""

from __future__ import annotations

from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document

from cli import commands, prompt
from cli.commands import COMMANDS
from cli.config import state


def _complete(completer: prompt.LunaCompleter, text: str) -> list[str]:
    return [c.text for c in completer.get_completions(Document(text), CompleteEvent())]


def test_slash_completes_every_command(tmp_path):
    completer = prompt.LunaCompleter(tmp_path)
    assert _complete(completer, "/") == list(COMMANDS)
    assert _complete(completer, "/i") == ["/init"]
    assert _complete(completer, "/c") == ["/confirm"]


def test_at_completes_workspace_paths(tmp_path):
    (tmp_path / "attachments").mkdir()
    (tmp_path / "attachments" / "report.json").write_text("{}")
    (tmp_path / "notes.md").write_text("")
    (tmp_path / ".runtime").mkdir()
    (tmp_path / ".runtime" / "secret").write_text("")
    completer = prompt.LunaCompleter(tmp_path)

    assert _complete(completer, "сравни @rep") == ["@attachments/report.json"]
    assert "@notes.md" in _complete(completer, "@")
    assert not any(".runtime" in c for c in _complete(completer, "@"))
    assert _complete(completer, "без собаки rep") == []


def test_fs_completes_directories_only(tmp_path):
    (tmp_path / "attachments").mkdir()
    (tmp_path / "notes.md").write_text("")
    assert _complete(prompt.LunaCompleter(tmp_path), "/fs ") == ["attachments/"]


def test_rollback_commands_are_retired(tmp_path):
    assert "/undo" not in COMMANDS
    assert "/cp" not in COMMANDS
    assert _complete(prompt.LunaCompleter(tmp_path), "/undo ") == []


def test_shift_tab_toggles_permission_mode(monkeypatch):
    monkeypatch.setitem(state, "perm", "act")
    prompt.toggle_permission_mode()
    assert state["perm"] == "plan"
    prompt.toggle_permission_mode()
    assert state["perm"] == "act"


async def test_help_lists_every_command(capsys):
    await commands.handle_command("/help")
    out = capsys.readouterr().out
    for name in COMMANDS:
        assert name in out


def test_current_project_listing_includes_session_picker(tmp_path):
    assert "/sessions" in _complete(prompt.LunaCompleter(tmp_path), "/ses")
