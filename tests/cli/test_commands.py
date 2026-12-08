"""CLI `/attach` — the console counterpart of the HTTP upload.

The CLI and HTTP API share the same path policy and size limits.
"""

from __future__ import annotations

from cli import commands
from core.agent.workspace import WorkspaceManager


def test_attach_copies_file_without_snapshots(client, tmp_path, capsys):
    source = tmp_path / "report.json"
    source.write_bytes(b'{"a": 1}')

    commands._attach(str(source))

    out = capsys.readouterr().out
    assert (client.entry.root / "attachments" / "report.json").read_bytes() == b'{"a": 1}'
    assert "attached: luna://attachments/report.json" in out
    assert not (client.entry.root / "checkpoints").exists()
    assert "checkpoint" not in out


def test_attach_lands_where_the_agent_looks(client, tmp_path):
    """Parity with the HTTP upload: the REPL puts the file in the same one directory."""
    source = tmp_path / "report.json"
    source.write_bytes(b"{}")

    commands._attach(str(source))

    (listed,) = WorkspaceManager(
        workspace_path=client.workspace, session_root=client.entry.root
    ).list_attachments()
    assert listed.path == "report.json"


def test_attach_handles_paths_with_spaces_and_quotes(client, tmp_path, capsys):
    """Windows paths contain spaces; the REPL takes the rest of the line as one path."""
    source = tmp_path / "my big report.json"
    source.write_bytes(b"{}")

    commands._attach(f'"{source}"')

    assert (client.entry.root / "attachments" / "my big report.json").is_file()
    assert "attached: luna://attachments/my big report.json" in capsys.readouterr().out


def test_attach_refuses_duplicate_until_overwrite(client, tmp_path, capsys):
    source = tmp_path / "report.json"
    source.write_bytes(b"first")
    commands._attach(str(source))

    source.write_bytes(b"second")
    commands._attach(str(source))
    assert "error:" in capsys.readouterr().out
    assert (client.entry.root / "attachments" / "report.json").read_bytes() == b"first"

    commands._attach(f"{source} --overwrite")
    assert (client.entry.root / "attachments" / "report.json").read_bytes() == b"second"


def test_attach_overwrite_flag_may_lead(client, tmp_path):
    """The flag is matched as a token, so its position on the line does not matter."""
    source = tmp_path / "report.json"
    source.write_bytes(b"first")
    commands._attach(str(source))

    source.write_bytes(b"second")
    commands._attach(f"--overwrite {source}")

    assert (client.entry.root / "attachments" / "report.json").read_bytes() == b"second"


def test_attach_without_argument_prints_usage(client, capsys):
    commands._attach("   ")
    assert "usage: /attach" in capsys.readouterr().out
    assert client.manager.list_sessions() == []


def test_attach_missing_source_reports_error(client, tmp_path, capsys):
    commands._attach(str(tmp_path / "nope.json"))
    assert "error:" in capsys.readouterr().out
    assert client.manager.list_sessions() == []


async def test_attach_is_dispatched_by_handle_command(client, tmp_path, capsys):
    source = tmp_path / "report.json"
    source.write_bytes(b"{}")

    assert await commands.handle_command(f"/attach {source}") is True

    assert (client.entry.root / "attachments" / "report.json").is_file()
    assert "attached:" in capsys.readouterr().out


async def test_help_lists_attach(capsys):
    await commands.handle_command("/help")
    assert "/attach" in capsys.readouterr().out


def test_attach_rejects_other_session_storage_before_creating_session(client):
    source = client.manager.catalog.root / "other" / "attachments" / "private.txt"
    source.parent.mkdir(parents=True)
    source.write_text("private", encoding="utf-8")
    commands._attach(str(source))
    assert client.selected is None


def test_failed_first_attachment_never_publishes_empty_session(client, tmp_path, monkeypatch):
    source = tmp_path / "input.txt"
    source.write_text("initial content", encoding="utf-8")

    def fail(self, *args, **kwargs):
        assert client.manager.list_sessions() == []
        raise OSError("upload failed")

    monkeypatch.setattr(WorkspaceManager, "attach", fail)
    commands._attach(str(source))
    assert client.selected is None
    assert client.manager.list_sessions() == []
    assert not list(client.manager.catalog.root.glob(".creating-*"))


async def test_managed_chat_accepts_its_own_workspace_as_an_attachment_source(client):
    session_id, _ = client.manager.create_session("standalone")
    client.select(session_id)
    source = client.workspace / "report.json"
    source.write_text("{}", encoding="utf-8")
    commands._attach("report.json")
    assert (client.entry.root / "attachments/report.json").read_text() == "{}"
