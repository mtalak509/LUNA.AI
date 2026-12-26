"""CLI rendering of the turn stream: what reaches the scrollback for each kind of event.

The view is driven with real StreamEvents and LangChain messages and records into a
non-terminal console, so there is no Live area and every line lands in the export.
"""

from __future__ import annotations

import json
from io import StringIO

from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from rich.console import Console

from cli.render import TurnView, edit_diff, summarize_args, summarize_result
from core.agent.base import StreamEvent


def _view() -> tuple[TurnView, Console]:
    out = Console(file=StringIO(), width=100, record=True, color_system=None)
    return TurnView(out, display="full"), out


def _ev(mode: str, data: object) -> StreamEvent:
    return StreamEvent(namespace="main", mode=mode, data=data)


def _call(name: str, args: dict) -> StreamEvent:
    msg = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "c1"}])
    return _ev("updates", {"model": {"messages": [msg]}})


def _result(name: str, content: str, status: str = "success") -> StreamEvent:
    msg = ToolMessage(content=content, name=name, tool_call_id="c1", status=status)
    return _ev("updates", {"tools": {"messages": [msg]}})


def test_summarize_args_is_one_short_line():
    line = summarize_args({"path": "report.json", "content": "x" * 500, "replace_all": False})
    assert line.startswith("path='report.json', content='xxx")
    assert len(line) <= 90
    assert "\n" not in summarize_args({"text": "a\nb"})


def test_summarize_result_keeps_first_lines_and_counts_the_rest():
    shown, hidden = summarize_result("\n".join(f"line {i}" for i in range(10)))
    assert shown == ["line 0", "line 1", "line 2"]
    assert hidden == 7
    assert summarize_result("") == (["(empty)"], 0)


def test_edit_diff_only_for_edit():
    diff = edit_diff("edit", {"old_string": '"price": 39.9', "new_string": '"price": 42'})
    plain = [t.plain for t in diff]
    assert '-"price": 39.9' in plain and '+"price": 42' in plain
    assert edit_diff("write", {"content": "x"}) == []


def test_markdown_answer_is_rendered():
    view, out = _view()
    view.start()
    for chunk in ("Нашла **цену**.\n\n", "| a | b |\n|---|---|\n| 1 | 2 |\n"):
        view.handle(_ev("messages", (AIMessageChunk(content=chunk), {"langgraph_node": "model"})))
    view.stop()
    text = out.export_text()
    assert "Нашла цену." in text  # ** ушли в форматирование
    assert "**" not in text
    assert "a  b" in text.replace("│", " ") and "1  2" in text.replace("│", " ")  # таблица
    assert "|" not in text


def test_full_tool_call_and_result_are_bounded():
    view, out = _view()
    view.handle(_call("read_file", {"path": "report.json"}))
    view.handle(_result("read_file", "\n".join(f"row {i}" for i in range(50))))
    text = out.export_text()
    assert "● read_file(path='report.json')" in text
    assert "⎿  row 0" in text
    assert "row 10" not in text
    assert "… 47 more lines" in text


def test_failed_tool_result_is_shown():
    view, out = _view()
    view.handle(_result("edit_file", "Пользователь отклонил выполнение действия.", "error"))
    assert "⎿  Пользователь отклонил" in out.export_text()


def test_shell_result_preserves_task_metadata_before_long_command_and_output():
    view, out = _view()
    content = json.dumps(
        {
            "task_id": "task-123",
            "command": "x" * 1000,
            "cwd": "/tmp",
            "status": "completed",
            "exit_code": 7,
            "reason": None,
            "output": "first\nsecond\nthird\nfourth",
            "next_offset": 50,
            "eof": False,
            "has_more": True,
        }
    )
    view.handle(_result("shell", content))
    text = out.export_text()
    for value in (
        "task-123",
        "completed",
        "exit_code=7",
        "next_offset=50",
        "has_more=True",
        "first",
    ):
        assert value in text


def test_shell_capture_error_is_visible_alongside_partial_output():
    view, out = _view()
    view.handle(
        _result(
            "shell",
            json.dumps(
                {
                    "task_id": "task-123",
                    "status": "stopped",
                    "output": "captured before failure",
                    "error": "disk write failed",
                }
            ),
        )
    )
    text = out.export_text()
    assert "captured before failure" in text
    assert "disk write failed" in text


def test_edit_call_shows_diff():
    view, out = _view()
    view.handle(_call("edit", {"path": "r.json", "old_string": "a: 1", "new_string": "a: 2"}))
    text = out.export_text()
    assert "-a: 1" in text and "+a: 2" in text
    assert "● edit(path='r.json')" in text  # old/new_string только в diff


def test_subagent_work_is_framed_and_indented():
    view, out = _view()
    ns = "subagent.reader_1"
    view.handle(_ev("custom", {"type": "namespace_open", "namespace": ns}))
    inner_call = AIMessage(
        content="", tool_calls=[{"name": "search_files", "args": {"query": "x"}, "id": "s1"}]
    )
    view.handle(
        _ev(
            "custom",
            {
                "type": "subagent_event",
                "namespace": ns,
                "mode": "messages",
                "data": (AIMessageChunk(content="ищу файл"), {"langgraph_node": "model"}),
            },
        )
    )
    view.handle(
        _ev(
            "custom",
            {
                "type": "subagent_event",
                "namespace": ns,
                "mode": "updates",
                "data": {"model": {"messages": [inner_call]}},
            },
        )
    )
    view.handle(_ev("custom", {"type": "namespace_close", "namespace": ns, "error": None}))
    lines = out.export_text().splitlines()
    assert lines[0] == f"  ┌─ subagent {ns} started"
    assert "  │ ищу файл" in lines
    assert "  │ ● search_files(query='x')" in lines
    assert lines[-1] == f"  └─ subagent {ns} finished"


def test_empty_subagent_event_is_skipped():
    view, out = _view()
    for mode in ("messages", "updates"):
        for data in (None, {}):
            event = {"type": "subagent_event", "namespace": "s", "mode": mode, "data": data}
            view.handle(_ev("custom", event))
    view.stop()
    assert out.export_text() == ""


def test_spinner_advances_between_refreshes():
    view, _ = _view()
    first = str(view._bottom().render(0.0))
    later = str(view._bottom().render(0.5))
    assert first.split()[0] != later.split()[0]


def test_subagent_error_is_reported():
    view, out = _view()
    view.handle(_ev("custom", {"type": "namespace_close", "namespace": "s", "error": "boom"}))
    assert "subagent s finished — error: boom" in out.export_text()


def test_document_patch_and_error_events():
    view, out = _view()
    view.handle(_ev("custom", {"type": "document_patch", "file": "r.json", "operations": [{}, {}]}))
    view.handle(_ev("error", {"code": "model_unavailable", "error": "Модель недоступна"}))
    view.handle(_ev("custom", {"type": "something_else"}))
    text = out.export_text()
    assert "✎ json_patch r.json: 2 ops" in text
    assert "✗ error: Модель недоступна" in text
    assert "[custom] {'type': 'something_else'}" in text


def test_gap_between_the_prompt_the_tools_and_the_answer():
    view, out = _view()
    view.start()
    view.handle(_call("ls", {"path": "."}))
    view.handle(_result("ls", "notes/"))
    view.handle(_call("ls", {"path": "notes/"}))
    view.handle(_result("ls", ""))
    view.handle(_ev("messages", (AIMessageChunk(content="Hello"), {"langgraph_node": "model"})))
    view.stop()
    lines = out.export_text().splitlines()
    assert lines[0] == ""
    second = lines.index("● ls(path='notes/')")
    assert lines[second - 1].strip() != ""
    answer = next(i for i, line in enumerate(lines) if "Hello" in line)
    assert lines[answer - 1] == ""


def test_answer_without_tools_has_a_single_gap():
    view, out = _view()
    view.start()
    view.handle(_ev("messages", (AIMessageChunk(content="Hello"), {})))
    view.stop()
    lines = out.export_text().splitlines()
    assert lines[0] == ""
    assert "Hello" in lines[1]


def test_tool_message_tokens_are_not_echoed():
    view, out = _view()
    view.handle(_ev("messages", (AIMessageChunk(content="raw"), {"langgraph_node": "tools"})))
    view.stop()
    assert out.export_text() == ""


def test_same_tool_stream_in_both_modes():
    events = [
        _call("edit", {"path": "report", "old_string": "old", "new_string": "new"}),
        _result("edit", "changed"),
        _ev(
            "custom",
            {
                "type": "subagent_event",
                "namespace": "a",
                "mode": "updates",
                "data": _call("read", {"path": "nested"}).data,
            },
        ),
        _ev(
            "custom",
            {
                "type": "subagent_event",
                "namespace": "a",
                "mode": "updates",
                "data": _result("read", "nested output").data,
            },
        ),
        _call("read", {"path": "bad"}),
        _result("read", "[red]problem[/red]\x1b[2J", "error"),
        _ev("messages", (AIMessageChunk(content="Done"), {})),
    ]
    for mode in ("compact", "full"):
        _, out = _view()
        view = TurnView(out, display=mode)
        for event in events:
            view.handle(event)
        view.stop()
        text = out.export_text()
        assert "● edit" in text and "│ ● read" in text and "Done" in text
        assert "[red]problem[/red]" in text and "\x1b" not in text
        assert "● edit(path='report')" in text and "│ ● read(path='nested')" in text
        for detail in ["-old", "+new", "changed", "nested output"]:
            assert (detail in text) == (mode == "full")


def test_compact_shell_failure():
    _, out = _view()
    view = TurnView(out)
    view.handle(
        _result(
            "shell",
            json.dumps(
                {"task_id": "s", "status": "completed", "exit_code": 1, "output": "failed test"}
            ),
        )
    )
    assert "failed test" in out.export_text()


def test_subagent_error_is_literal_in_both_modes():
    for display in ("compact", "full"):
        _, out = _view()
        view = TurnView(out, display=display)
        for event in ["namespace_open", "namespace_close"]:
            view.handle(
                _ev("custom", {"type": event, "namespace": "job\x1b[2J", "error": "bad\x1b[2J"})
            )
            assert "\x1b" not in view.activity
        text = out.export_text()
        assert "bad" in text and "\x1b" not in text


def test_compact_arguments():
    _, out = _view()
    view = TurnView(out)
    for name, args in [
        ("ls", {}),
        ("find", {"path": "docs", "pattern": "*.md"}),
        ("grep", {"pattern": "total", "path": ".", "glob": "*.md"}),
        ("read", {"limit": 2, "path": "a", "offset": 3}),
        ("edit", {"path": "a", "old_string": "x", "new_string": "y"}),
        ("write", {"path": "b", "content": "private"}),
        ("rm", {"path": "c"}),
        ("shell", {"action": "run", "command": "echo ok", "background": True}),
        ("shell", {"action": "output", "task_id": "job", "offset": 9}),
        ("shell", {"action": "status", "task_id": "job"}),
        ("shell", {"action": "stop", "task_id": "job"}),
        ("ask_user", {"question": "When?", "context_for_main": "private"}),
        ("select_from_options", {"question": "Which?", "options": ["private"]}),
        ("delegate_to_subagent", {"subagent_type": "default-subagent", "task_text": "Check"}),
        ("unknown", {"content": "private"}),
    ]:
        view.handle(_call(name, args))
    assert out.export_text().splitlines() == [
        "● ls(path='.')",
        "● find(pattern='*.md', path='docs')",
        "● grep(pattern='total', path='.', glob='*.md')",
        "● read(path='a', offset=3, limit=2)",
        "● edit(path='a')",
        "● write(path='b')",
        "● rm(path='c')",
        "● shell(action='run', command='echo ok', background=True)",
        "● shell(action='output', task_id='job', offset=9)",
        "● shell(action='status', task_id='job')",
        "● shell(action='stop', task_id='job')",
        "● ask_user(question='When?')",
        "● select_from_options(question='Which?')",
        "● delegate_to_subagent(task_text='Check')",
        "● unknown",
    ]


def test_compact_call_fits_terminal():
    out = Console(file=StringIO(), width=32, record=True, color_system=None)
    view = TurnView(out)
    view.handle(_call("read", {"path": "[red]報告\n\x1b[2J" + "界" * 70}))
    text = out.export_text()
    assert len(text.splitlines()) == 1
    assert "[red]報告" in text and "\x1b" not in text
    assert text.rstrip().endswith("…")


def test_memory_warning_is_a_literal_note_in_both_modes():
    for mode in ("compact", "full"):
        _, out = _view()
        view = TurnView(out, display=mode)
        message = "[bold]LUNA.md[/bold] could not be read."
        view.handle(_ev("custom", {"type": "project_memory_warning", "message": message}))
        assert out.export_text().splitlines() == [f"⚠ {message}"]
