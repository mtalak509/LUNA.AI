"""Replay saved conversations through the same commands users run."""

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from cli import commands
from core.agent.messages import MessageStore


async def test_history_command_is_removed(capsys):
    assert "/history" not in commands.COMMANDS
    await commands.handle_command("/help")
    assert "/history" not in capsys.readouterr().out
    await commands.handle_command("/history")
    assert "unknown command" in capsys.readouterr().out


async def test_sessions_renders_saved_conversation(client, capsys):
    session_id = client.runner().session_id
    store = MessageStore(client.entry.root)
    store.append(
        [
            HumanMessage(content="Check [red]this[/red]\nplease"),
            AIMessage(
                content=[
                    {"type": "reasoning", "text": "private reasoning"},
                    {"type": "function_call", "name": "ls", "call_id": "call_hidden"},
                ],
                tool_calls=[{"name": "ls", "args": {"path": "."}, "id": "call_hidden"}],
            ),
            ToolMessage(content="one\ntwo\nthree\nfour", name="ls", tool_call_id="call_hidden"),
            AIMessage(
                content=[
                    {"type": "text", "text": "**Files**\nHere\n\n", "id": "msg_hidden"},
                    {"type": "output_text", "text": "- alpha\n- beta", "phase": "final_answer"},
                ]
            ),
        ]
    )
    path = client.entry.root / ".runtime" / "messages.jsonl"
    before = path.read_bytes()
    client.new_session()
    capsys.readouterr()
    await commands.handle_command(f"/sessions {session_id}")
    opened = capsys.readouterr().out
    assert client.selected == session_id
    assert path.read_bytes() == before
    assert "> Check [red]this[/red]\nplease" in opened
    assert opened.count("● ls(path='.')") == 1
    assert "⎿  one" in opened and "… 1 more line" in opened and "four" not in opened
    assert "Files\n  Here" in opened and "alpha" in opened and "beta" in opened
    for hidden in ("**", "\\n", "private reasoning", "function_call", "_hidden", "final_answer"):
        assert hidden not in opened


async def test_compacted_history_shows_summary_and_visible_tail(client, capsys):
    session_id = client.runner().session_id
    store = MessageStore(client.entry.root)
    store.append([HumanMessage(content="old message")])
    store.append_summary(HumanMessage(content="**Earlier** work"), head=1)
    store.append(
        [
            HumanMessage(content=[{"type": "text", "text": "Next question"}]),
            AIMessage(content=["Plain ", {"type": "text", "text": "answer"}]),
            AIMessage(content=[{"type": "thinking", "thinking": "hidden"}]),
            AIMessage(content="Legacy **answer**"),
        ]
    )
    client.new_session()
    await commands.handle_command(f"/sessions {session_id}")
    text = capsys.readouterr().out
    assert "Summary" in text and "Earlier work" in text
    assert "old message" not in text and "hidden" not in text
    assert "> Next question" in text and "Plain answer" in text and "Legacy answer" in text
