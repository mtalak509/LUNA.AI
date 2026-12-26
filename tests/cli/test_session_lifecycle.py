"""Exercise selection, persistence, rebinding, and shutdown through the REPL adapters."""

import asyncio
import os
from pathlib import Path

import pytest
from langchain_core.messages import HumanMessage

from cli import app, commands, prompt
from cli.config import state
from cli.session import ProjectSessions
from core.agent.messages import MessageStore
from core.agent.shell.models import PreparedRun


async def test_selecting_existing_session_creates_no_empty_record(client):
    assert client.manager.list_sessions() == []
    a = client.runner()
    b = ProjectSessions(client.manager, Path.cwd()).runner()
    parent, _ = client.manager.create_session("standalone", project=Path.cwd().parent)
    new = ProjectSessions(client.manager, Path.cwd())
    state["projects"] = new

    assert a.session_id != b.session_id
    assert len(client.manager.list_sessions(project=Path.cwd())) == 2
    await commands.handle_command(f"/sessions {parent}")
    assert new.selected is None
    await commands.handle_command(f"/sessions {a.session_id}")
    assert new.selected == a.session_id
    assert new.workspace == Path.cwd()
    assert len(client.manager.list_sessions()) == 3


async def test_rebind_missing_project_after_preview(client, tmp_path, monkeypatch, capsys):
    a = client.runner()
    b, _ = client.manager.create_session("standalone", project=client.workspace)
    store = MessageStore(client.entry.root)
    store.append([HumanMessage(content="recover this conversation")])
    original = client.workspace
    replacement = tmp_path / "moved"
    monkeypatch.chdir(tmp_path)
    original.rename(replacement)
    state["projects"] = ProjectSessions(client.manager, replacement)

    async def choose_path(_):
        return str(replacement)

    async def cancel(*_):
        return False

    monkeypatch.setattr(prompt, "ask_text", choose_path)
    monkeypatch.setattr(prompt, "ask_choice", cancel)
    await commands.handle_command(f"/sessions --all {a.session_id}")
    assert "recover this conversation" in capsys.readouterr().out
    assert client.manager.catalog.read(a.session_id).workspace == original

    script_repl(monkeypatch, "/init")
    await app._run_repl()
    assert "Saved project:" in capsys.readouterr().out
    assert state["projects"].selected == a.session_id
    assert client.manager.catalog.read(a.session_id).workspace == original
    assert [m.content for m in store.load()] == ["recover this conversation"]

    async def confirm(*_):
        return True

    monkeypatch.setattr(prompt, "ask_choice", confirm)
    await commands.handle_command(f"/rebind {replacement}")
    assert client.manager.catalog.read(a.session_id).workspace == replacement
    assert client.manager.catalog.read(b).workspace == original


async def test_reset_preserves_project_and_history(client):
    marker = client.workspace / "user.txt"
    marker.write_text("keep", encoding="utf-8")
    old = client.runner()
    MessageStore(client.entry.root).append([HumanMessage(content="keep history")])
    await commands.handle_command("/reset")
    assert client.selected is None
    assert len(client.manager.list_sessions()) == 1
    assert marker.read_text(encoding="utf-8") == "keep"
    assert (
        MessageStore(client.manager.catalog.read(old.session_id).root).load()[0].content
        == "keep history"
    )


@pytest.mark.parametrize("ending", ["quit", "eof", "cancel", "error", "init_error"])
async def test_repl_cleans_up_jobs_from_previous_conversation(
    client, tmp_path, monkeypatch, ending
):
    first = client.runner()
    command = "Start-Sleep -Seconds 300" if os.name == "nt" else "sleep 300"
    job = await first.shell_manager.run(PreparedRun(command, client.workspace, True, None, "main"))
    client.new_session()
    assert first.shell_manager.status(job.task_id).status == "running"
    monkeypatch.setattr(app, "bootstrap_process", lambda: client)
    monkeypatch.setattr(app, "CLI_ROOT", tmp_path)

    class Input:
        def __init__(self):
            if ending == "init_error":
                raise ValueError("input initialization failed")

        async def read(self):
            if ending == "quit":
                return "/quit"
            if ending == "eof":
                raise EOFError
            if ending == "cancel":
                raise asyncio.CancelledError
            raise ValueError("input failed")

    monkeypatch.setattr(app, "Prompter", Input)
    if ending in {"error", "init_error"}:
        with pytest.raises(ValueError):
            await app.main()
    else:
        await app.main()
    assert first.shell_manager.status(job.task_id).reason == "session_closed"


async def test_turn_materializes_exact_launch_directory_once(client, monkeypatch):
    lines = iter(("first message", "second message", "/quit"))

    class Input:
        async def read(self):
            return next(lines)

    sessions = []

    async def drive(session, text):
        sessions.append(session.session_id)
        entry = client.manager.catalog.read(session.session_id)
        (entry.workspace / "marker.txt").write_text(text, encoding="utf-8")

    monkeypatch.setattr(app, "Prompter", Input)
    monkeypatch.setattr(app, "drive_turn", drive)
    assert client.manager.list_sessions() == []
    await app._run_repl()
    assert sessions == [client.selected, client.selected]
    assert (Path.cwd() / "marker.txt").read_text(encoding="utf-8") == "second message"
    assert not (Path.cwd().parent / "marker.txt").exists()


async def test_fs_and_completion_prune_service_directory_and_its_symlink(client, tmp_path):
    from cli.prompt import workspace_files

    state["projects"] = ProjectSessions(client.manager, tmp_path)
    client.manager.catalog.root.mkdir(parents=True)
    try:
        (tmp_path / "alias").symlink_to(
            client.manager.catalog.root.parent, target_is_directory=True
        )
    except OSError as exc:
        pytest.skip(f"Directory symlinks unavailable: {exc}")
    paths = workspace_files(state["projects"].scope())
    assert "home/" not in paths
    assert "alias/" not in paths
    assert "project/" in paths


async def test_switch_then_reset_keeps_the_selected_project_as_the_new_binding(client, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    source = other / "two  spaces.txt"
    source.write_text("other project", encoding="utf-8")
    session_id, _ = client.manager.create_session("standalone", project=other)

    await commands.handle_command(f"/sessions --all {session_id}")
    await commands.handle_command("/reset")
    assert client.selected is None
    assert client.workspace == other
    assert len(client.manager.list_sessions()) == 1
    await commands.handle_command('/attach "two  spaces.txt"')
    assert client.selected != session_id
    assert (client.entry.root / "attachments" / source.name).read_text() == "other project"
    assert len(client.manager.list_sessions(project=other)) == 2


async def test_busy_selection_can_show_history_and_does_not_modify_attachments(client, tmp_path):
    from core.agent.ownership import SessionBusy

    session_id = client.runner().session_id
    marker = tmp_path / "incoming.txt"
    marker.write_text("pending", encoding="utf-8")
    MessageStore(client.entry.root).append([HumanMessage(content="previous turn")])
    client.new_session()
    with client.manager.mutation(session_id):
        await commands.handle_command(f"/sessions {session_id}")
        assert client.selected == session_id
        with pytest.raises(SessionBusy):
            client.attach(marker, overwrite=False)
        assert not (client.entry.root / "attachments").exists()
        assert MessageStore(client.entry.root).load()[0].content == "previous turn"


async def test_sessions_recovers_selected_session_after_owner_exits(client, capsys):
    from langchain_core.messages import AIMessage, ToolMessage

    session_id = client.runner().session_id
    store = MessageStore(client.entry.root)
    call = {"name": "read", "args": {}, "id": "pending"}
    store.append([AIMessage(content="", tool_calls=[call])])
    with client.manager.mutation(session_id):
        client.manager.catalog.update(client.entry, turn_status="running")
        await commands.handle_command(f"/sessions {session_id}")
        assert "(running)" in capsys.readouterr().out
    await commands.handle_command(f"/sessions {session_id}")
    assert "(interrupted)" in capsys.readouterr().out
    assert isinstance(store.load()[-1], ToolMessage)


async def test_attachment_fixes_model_before_first_message(client, tmp_path, monkeypatch):
    from core.agent.base import StreamEvent
    from core.agent.bootstrap import SessionAgent
    from core.config import SetupDraft, load_settings, save_settings

    home = client.manager.catalog.root.parent
    source = tmp_path / "first.txt"
    source.write_text("example")
    a = client.current_binding()
    assert a.model_id == "first"
    client.attach(source, overwrite=False)
    draft = SetupDraft(load_settings(home))
    draft.edit("ollama")
    draft.select_default("second")
    save_settings(home, draft)
    assert client.current_binding() == a
    received = []

    async def stream(self, *args, **kwargs):
        received.append(self.model_binding)
        yield StreamEvent("main", "messages", {"chunk": "ok"})

    monkeypatch.setattr(SessionAgent, "run_stream", stream)
    runner = client.runner()
    runner.run_turn("read first.txt")
    await runner.wait_turn()
    assert received == [a]
    await commands.handle_command("/reset")
    assert client.selected is None
    assert client.current_binding().model_id == "second"
    client.runner()
    assert client.entry.model_binding.model_id == "second"
    client.select(runner.session_id)
    assert client.current_binding() == a


async def test_legacy_is_view_only(client, capsys, monkeypatch):
    import json

    client.runner()
    path = client.entry.root / "session.json"
    data = json.loads(path.read_text())
    data.pop("model_binding")
    data["format"] = "luna.session.v1"
    path.write_text(json.dumps(data))
    before = path.read_bytes()
    await commands.handle_command(f"/sessions {client.selected}")
    assert client.selected in capsys.readouterr().out
    assert "view-only" in prompt.model_label()
    (client.workspace / "report").touch()
    await commands.handle_command("/attach report")
    await commands.handle_command("/plan")
    prompt.toggle_permission_mode()
    assert not (client.entry.root / "attachments").exists()
    capsys.readouterr()
    monkeypatch.setattr(prompt, "is_interactive", lambda: True)
    script_repl(monkeypatch, "/init")
    await app._run_repl()
    assert "view-only" in capsys.readouterr().out
    assert path.read_bytes() == before
    await commands.handle_command("/reset")
    assert prompt.model_label() == "ollama · first"


@pytest.mark.parametrize("interactive", [True, False])
async def test_repl_prompt_spacing(client, monkeypatch, capsys, interactive):
    lines = iter(("/setup", "hello", "/quit"))

    class Input:
        async def read(self):
            line = next(lines)
            if interactive:
                print(f"> {line}")
            return line

    async def command(line):
        if line == "/quit":
            return False
        print("Settings saved")
        return True

    async def drive(session, text):
        print("Answer")

    monkeypatch.setattr(prompt, "is_interactive", lambda: interactive)
    monkeypatch.setattr(app, "Prompter", Input)
    monkeypatch.setattr(app, "handle_command", command)
    monkeypatch.setattr(app, "drive_turn", drive)
    print("Project")
    await app._run_repl()
    expected = (
        "Project\n\n> /setup\nSettings saved\n\n> hello\nAnswer\n\n> /quit\n"
        if interactive
        else "Project\nSettings saved\nAnswer\n\n"
    )
    assert capsys.readouterr().out == expected


@pytest.mark.parametrize(
    "size,expected",
    [
        (8, None),
        (16, "LUNA.md: loaded 16384 of 32768 bytes. Warning threshold: 8192."),
        (40, "32 KiB"),
    ],
)
async def test_memory_notice_first_use_after_attachment(client, monkeypatch, size, expected):
    from core.agent import base, bootstrap
    from core.agent.session import SessionManager

    class Graph:
        async def astream(self, *args, **kwargs):
            yield "custom", {"type": "normal"}

    monkeypatch.setattr(base, "create_agent", lambda **kwargs: Graph())
    secret = "private-file-text"
    (client.workspace / "LUNA.md").write_bytes(secret.encode().ljust(size * 1024, b"x"))
    source = client.workspace / "incoming.txt"
    source.touch()
    client.attach(source, overwrite=False)
    entry = client.entry
    sessions_root = client.manager.catalog.root
    factories = bootstrap.build_agent_factory(bootstrap.init_process(sessions_root.parent))

    async def collect(runner):
        runner.run_turn("hello")
        await runner.wait_turn()
        events = []
        async for event in runner.events():
            if event.mode == "control" and event.data.get("type") == "turn_done":
                break
            events.append(event)
        assert events[-1].data == {"type": "normal"}
        for notice in events[:-1]:
            assert (notice.namespace, notice.mode) == ("main", "custom")
            assert notice.data["type"] == "project_memory_warning"
            assert expected is not None
            if size == 16:
                assert notice.data["message"] == expected
            else:
                assert "LUNA.md" in notice.data["message"] and expected in notice.data["message"]
            assert secret not in notice.data["message"]
            journal = (entry.root / ".runtime/messages.jsonl").read_text(encoding="utf-8")
            assert notice.data["message"] not in journal
        return len(events) - 1

    counts = []
    for turns in (2, 1):
        manager = SessionManager(sessions_root, factories)
        try:
            runner = manager.get_session(entry.session_id)
            for _ in range(turns):
                counts.append(await collect(runner))
        finally:
            await manager.close()
    assert counts == ([1, 0, 1] if expected else [0, 0, 0])


def script_repl(monkeypatch, *lines):
    commands = iter((*lines, "/quit"))

    class Input:
        async def read(self):
            return next(commands)

    monkeypatch.setattr(app, "Prompter", Input)


@pytest.mark.parametrize(
    "line,asset,output",
    [
        ("/init\tunexpected", None, "usage: /init"),
        ("/initialize", None, "unknown command"),
        ("/init", None, "init_memory.en.md"),
        ("/init", "---\nmetadata\n---\n   ", "empty"),
    ],
)
async def test_invalid_init_keeps_prospective_session(
    client, monkeypatch, capsys, line, asset, output
):
    if asset is not None:
        root = client.manager.catalog.root.parent / "procedures"
        root.mkdir()
        (root / "init_memory.en.md").write_text(asset, encoding="utf-8")
    script_repl(monkeypatch, line)
    await app._run_repl()
    assert output in capsys.readouterr().out
    assert client.selected is None
    assert client.manager.list_sessions() == []


@pytest.mark.parametrize("outcome", ["decline", "interrupt", "accept"])
async def test_init_runs_normal_turns_in_selected_session(client, monkeypatch, outcome):
    from core.agent import base, bootstrap
    from core.agent.session import SessionManager
    from core.agent.tools._hitl import get_hitl_registry

    calls = []
    answers = []

    class Graph:
        async def astream(self, inputs, *, context, **kwargs):
            calls.append(
                (context.session_id, context.permission_mode, inputs["messages"][-1].content)
            )
            if context.permission_mode == "act":
                hid, future = get_hitl_registry().register(context.session_id)
                yield "custom", {"type": "hitl_confirm", "hitl_id": hid, "kind": "confirm"}
                answers.append(await future)

    async def choose(*_):
        if outcome == "interrupt":
            raise KeyboardInterrupt
        return outcome == "accept"

    root = client.manager.catalog.root
    procedures = bootstrap.init_process(root.parent)
    (procedures / "init_memory.en.md").write_text(
        "---\nmeta\n---\nExpanded turn\n", encoding="utf-8"
    )
    manager = SessionManager(root, bootstrap.build_agent_factory(procedures))
    selected = ProjectSessions(manager, client.workspace)
    monkeypatch.setitem(state, "projects", selected)
    monkeypatch.setattr(base, "create_agent", lambda **kwargs: Graph())
    monkeypatch.setattr(prompt, "ask_choice", choose)
    script_repl(monkeypatch, "/plan", "/init", "/act", "/confirm", "/init")
    try:
        await app._run_repl()
        assert calls == [
            (selected.selected, "plan", "Expanded turn"),
            (selected.selected, "act", "Expanded turn"),
        ]
        assert len(manager.list_sessions()) == 1
        assert selected.entry.turn_status == (
            "cancelled" if outcome == "interrupt" else "completed"
        )
        assert answers == ([] if outcome == "interrupt" else [outcome == "accept"])
        assert [m.content for m in MessageStore(selected.entry.root).load()] == [
            "Expanded turn",
            "Expanded turn",
        ]
        assert not (client.workspace / "LUNA.md").exists()
    finally:
        await manager.close()
