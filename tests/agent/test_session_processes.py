"""Local handoff through real AgentSession turns in separate OS processes."""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from core.agent import bootstrap
from core.agent.messages import MessageStore
from core.agent.ownership import SessionBusy
from core.agent.session import SessionManager
from core.agent.shell.models import PreparedRun
from core.config import InfraConfig

_REPO = Path(__file__).resolve().parents[2]


class OfflineGraph:
    """Replace model generation only. Session admission and persistence run normally."""

    async def astream(self, payload, *, context, **kwargs):
        messages = payload["messages"]
        request = messages[-1].content
        if request == "interrupt":
            call = {"id": "first-write", "name": "write", "args": {"path": "done.txt"}}
            yield "updates", {"model": {"messages": [AIMessage(content="", tool_calls=[call])]}}
            (context.workspace_path / "done.txt").write_text("committed", encoding="utf-8")
            with (context.session_root / ".runtime/messages.jsonl").open("ab") as journal:
                journal.write(b'{"kind":"message","data":"\xe2')
            print("ready", flush=True)
            await asyncio.Event().wait()
        elif request == "background":
            command = "Start-Sleep -Seconds 60" if os.name == "nt" else "sleep 60"
            result = await context.shell_manager.run(
                PreparedRun(command, context.workspace_path, True, None, "main")
            )
            assert result.status == "running"
        elif request == "continue":
            assert [item.type for item in messages] == ["human", "ai", "tool", "human"]
            assert messages[-2].tool_call_id == "first-write"
            (context.workspace_path / "continued.txt").write_text("resumed", encoding="utf-8")
        yield "updates", {"model": {"messages": [AIMessage(content="finished")]}}


@contextmanager
def offline_graph():
    with (
        patch("core.agent.base.build_chat_model", return_value=object()),
        patch("core.agent.base.create_agent", return_value=OfflineGraph()),
        patch.object(bootstrap, "get_config", return_value=InfraConfig(rag_enabled=False)),
    ):
        yield


def manager_for(root: Path) -> SessionManager:
    return SessionManager(root, bootstrap.build_agent_factory(_REPO / "core/procedures"))


async def worker(root: Path, session_id: str, request: str) -> None:
    manager = manager_for(root)
    try:
        with offline_graph():
            session = manager.get_session(session_id)
            assert session is not None
            session.run_turn(request)
            await session.wait_turn()
            assert manager.catalog.read(session_id).turn_status == "completed"
            print("ready", flush=True)
            await asyncio.to_thread(sys.stdin.readline)
    finally:
        await manager.close()


@asynccontextmanager
async def remote_owner(
    root: Path, session_id: str, request: str
) -> AsyncIterator[asyncio.subprocess.Process]:
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        "import runpy,sys; runpy.run_path(sys.argv.pop(1), run_name='__main__')",
        __file__,
        str(root),
        session_id,
        request,
        cwd=_REPO,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        assert proc.stdout is not None
        assert await asyncio.wait_for(proc.stdout.readline(), timeout=30) == b"ready\n"
        yield proc
    finally:
        if proc.stdin:
            proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except TimeoutError:
            proc.kill()
            await proc.wait()


async def test_crashed_turn_reopens_once_then_continues_with_valid_history(tmp_path):
    manager = manager_for(tmp_path / "home/sessions")
    project = tmp_path / "project"
    moved = tmp_path / "moved"
    project.mkdir()
    moved.mkdir()
    session_id, runner = manager.create_session("standalone", project)
    store = MessageStore(manager.catalog.read(session_id).root)
    try:
        async with remote_owner(manager.catalog.root, session_id, "interrupt") as proc:
            assert manager.list_sessions()[0]["is_busy"]
            assert len(store.load_ui_messages()["messages"]) == 2
            with pytest.raises(SessionBusy):
                runner.run_turn("competing request")
            proc.kill()
            await proc.wait()
        (observed,) = manager.list_sessions()
        assert observed["turn_status"] == "interrupted"
        assert manager.list_sessions()[0]["revision"] == observed["revision"]
        recovered = store.load()
        assert isinstance(recovered[-1], ToolMessage)
        assert recovered[-1].tool_call_id == "first-write"
        assert (project / "done.txt").read_text() == "committed"
        await manager.rebind(session_id, moved)
        with offline_graph():
            runner.run_turn("continue")
            await runner.wait_turn()
        assert manager.catalog.read(session_id).turn_status == "completed"
        assert (moved / "continued.txt").read_text() == "resumed"
        assert not (project / "continued.txt").exists()
        assert [item.type for item in store.load()] == ["human", "ai", "tool", "human", "ai"]
    finally:
        await manager.close()


async def test_remote_background_job_blocks_rebind_and_delete_after_turn(tmp_path):
    manager = manager_for(tmp_path / "home/sessions")
    project = tmp_path / "project"
    project.mkdir()
    session_id, _ = manager.create_session("standalone", project)
    try:
        async with remote_owner(manager.catalog.root, session_id, "background") as proc:
            assert manager.catalog.read(session_id).turn_status == "completed"
            with pytest.raises(SessionBusy):
                await manager.rebind(session_id, tmp_path)
            with pytest.raises(SessionBusy):
                await manager.delete_session(session_id)
        assert proc.returncode == 0
        await manager.rebind(session_id, tmp_path)
        await manager.delete_session(session_id)
        assert project.is_dir()
    finally:
        await manager.close()


if __name__ == "__main__":
    asyncio.run(worker(Path(sys.argv[1]), sys.argv[2], sys.argv[3]))
