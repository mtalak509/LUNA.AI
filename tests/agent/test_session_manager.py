"""Тесты SessionManager: create/get/list/delete, delete при активном ходе."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import pytest

from core.agent.base import StreamEvent
from core.agent.session import SessionManager


class FakeAgent:
    """Подмена BaseAgent: run_stream делегирует инжектированной async-gen фабрике."""

    def __init__(self, gen_factory):
        self._gen_factory = gen_factory

    def run_stream(self, text, *, permission_mode, decision_mode, session_id):
        return self._gen_factory(text)


async def _one_event_gen(text):
    yield StreamEvent("main", "messages", {"chunk": "hi"})


async def _hang_forever_gen(text):
    await asyncio.Event().wait()  # висит вечно (до cancel)
    yield StreamEvent("main", "messages", {"never": True})


def _manager(session_root: Path, gen_factory=_one_event_gen) -> SessionManager:
    """Менеджер с фейковыми фабриками — сборка агента (bootstrap/конфиг) не нужна."""
    factory = lambda session_root: FakeAgent(gen_factory)  # noqa: E731
    return SessionManager(session_root, agent_factories={"standalone": factory, "custom": factory})


# --- create -------------------------------------------------------------------


def test_create_mints_id_and_dir_and_registers(session_root):
    manager = _manager(session_root)
    session_id, session = manager.create_session("standalone")

    assert (session_root / session_id).is_dir()
    assert manager.get_session(session_id) is session
    assert session.session_id == session_id
    # дефолтные режимы новой сессии
    assert (session.permission_mode, session.decision_mode) == ("act", "confirm")


def test_create_passes_session_root_to_factory(session_root):
    seen: list[Path] = []

    def factory(session_root: Path) -> FakeAgent:
        seen.append(session_root)
        return FakeAgent(_one_event_gen)

    manager = SessionManager(session_root, agent_factories={"standalone": factory})
    session_id, _ = manager.create_session("standalone")
    assert seen == [session_root / session_id]


def test_create_ids_unique(session_root):
    manager = _manager(session_root)
    ids = {manager.create_session("standalone")[0] for _ in range(5)}
    assert len(ids) == 5


def test_create_stores_profile_per_session(session_root):
    """Профиль сессии = аргумент create, не глобальный дефолт (регрессия AR-2)."""
    manager = _manager(session_root)
    _, custom = manager.create_session("custom")
    _, standalone = manager.create_session("standalone")
    assert custom.profile == "custom"
    assert standalone.profile == "standalone"
    assert {e["profile"] for e in manager.list_sessions()} == {"custom", "standalone"}


def test_create_unknown_profile_raises_before_disk(session_root):
    """Неизвестный профиль → ValueError ДО mkdir: на диске не остаётся сироты."""
    manager = _manager(session_root)
    with pytest.raises(ValueError):
        manager.create_session("wtf")
    assert list(session_root.iterdir()) == []


def test_create_refuses_to_reuse_existing_dir(session_root, monkeypatch):
    """Paranoia-check: коллизия id с живой директорией → ошибка, а не молчаливое затирание."""
    manager = _manager(session_root)
    fixed = uuid.uuid4()
    monkeypatch.setattr("core.agent.catalog.uuid.uuid4", lambda: fixed)
    (session_root / fixed.hex).mkdir()
    with pytest.raises(FileExistsError):
        manager.create_session("standalone")


# --- get / list ---------------------------------------------------------------


def test_get_unknown_returns_none(session_root):
    assert _manager(session_root).get_session("nope") is None


def test_list_sessions_fields(session_root):
    manager = _manager(session_root)
    session_id, session = manager.create_session("standalone")

    (listing,) = manager.list_sessions()
    assert listing["session_id"] == session_id
    assert listing["is_busy"] is False
    assert listing["permission_mode"] == "act"
    assert listing["decision_mode"] == "confirm"
    # обе метки времени — ISO-строки (голый datetime не пережил бы json.dumps)
    assert listing["created_at"] == str(listing["created_at"])
    assert listing["last_activity"] == str(listing["last_activity"])


def test_list_sessions_empty(session_root):
    assert _manager(session_root).list_sessions() == []


# --- delete -------------------------------------------------------------------


async def test_delete_removes_registry_and_disk(session_root):
    manager = _manager(session_root)
    session_id, _ = manager.create_session("standalone")

    await manager.delete_session(session_id)

    assert manager.get_session(session_id) is None
    assert not (session_root / session_id).exists()
    assert manager.list_sessions() == []


async def test_delete_unknown_raises_keyerror(session_root):
    """Неизвестный id → KeyError (server.py мапит в 404)."""
    with pytest.raises(KeyError):
        await _manager(session_root).delete_session("nope")


async def test_delete_conflicts_with_active_turn(session_root):
    manager = _manager(session_root, gen_factory=_hang_forever_gen)
    session_id, session = manager.create_session("standalone")
    session.run_turn("go")
    with pytest.raises(RuntimeError, match="busy"):
        await manager.delete_session(session_id)
    await session.close()
    await manager.delete_session(session_id)
    assert manager.get_session(session_id) is None


async def test_delete_idle_session_is_clean(session_root):
    """delete без активного хода — cancel_turn() no-op, wait_turn() не виснет."""
    manager = _manager(session_root)
    session_id, _ = manager.create_session("standalone")
    await asyncio.wait_for(manager.delete_session(session_id), timeout=1.0)
    assert manager.list_sessions() == []


def test_failed_session_creation_drops_only_session_data(session_root, tmp_path):
    def failed_factory(root, **kwargs):
        raise ValueError("cannot construct session")

    manager = SessionManager(session_root, {"standalone": failed_factory})
    project = tmp_path / "project"
    project.mkdir()
    with pytest.raises(ValueError, match="cannot construct"):
        manager.create_session("standalone", project)
    assert project.exists()
    assert manager.list_sessions() == []


@pytest.mark.parametrize("outcome", ["cancelled", "raised", "error_event"])
async def test_unfinished_turn_closes_pending_calls_before_releasing_session(session_root, outcome):
    from langchain_core.messages import AIMessage, ToolMessage

    from core.agent.messages import MessageStore

    awaiting_confirmation = asyncio.Event()

    async def pending(text):
        requested = {"name": "write", "args": {}, "id": "call-1"}
        store.append([AIMessage(content="", tool_calls=[requested])])
        awaiting_confirmation.set()
        if outcome == "cancelled":
            await asyncio.Event().wait()
        elif outcome == "raised":
            raise RuntimeError("agent failed")
        else:
            yield StreamEvent("main", "error", {"code": "model_unavailable"})

    manager = _manager(session_root, pending)
    session_id, runner = manager.create_session("standalone")
    store = MessageStore(session_root / session_id)
    runner.run_turn("update the report")
    await asyncio.wait_for(awaiting_confirmation.wait(), timeout=3)
    if outcome == "cancelled":
        runner.cancel_turn()
    await runner.wait_turn()

    expected_status = "cancelled" if outcome == "cancelled" else "failed"
    assert manager.catalog.read(session_id).turn_status == expected_status
    messages = store.load()
    assert len(messages) == 2
    assert isinstance(messages[-1], ToolMessage)
    assert messages[-1].tool_call_id == "call-1"


async def test_catalog_write_failure_still_ends_stream_and_releases_turn(session_root, monkeypatch):
    manager = _manager(session_root)
    session_id, session = manager.create_session("standalone")
    update = manager.catalog.update

    def no_space(record, **changes):
        if changes.get("turn_status") == "completed":
            raise OSError("out of space")
        return update(record, **changes)

    monkeypatch.setattr(manager.catalog, "update", no_space)
    turn_id = session.run_turn("hello")
    await session.wait_turn()

    async def read_to_end():
        events = []
        async for event in session.events():
            events.append(event)
            if event.mode == "control" and event.data.get("type") == "turn_done":
                return events

    events = await asyncio.wait_for(read_to_end(), timeout=1)
    assert any(event.mode == "error" and event.data.get("turn_id") == turn_id for event in events)
    monkeypatch.setattr(manager.catalog, "update", update)
    assert manager.ownership.observe(session_id).turn_status == "completed"


def test_explicit_binding_and_legacy_admission(session_root):
    import json

    from core.config import provider_defaults

    manager = _manager(session_root / "empty/sessions")
    binding = provider_defaults("openai").bind("other")
    session_id, session = manager.create_session("standalone", model_binding=binding)
    entry = manager.catalog.read(session_id)
    assert entry.model_binding == binding
    path = entry.root / "session.json"
    data = json.loads(path.read_text())
    del data["model_binding"]
    data["format"] = "luna.session.v1"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="view-only"):
        session.run_turn("no inference")
    with pytest.raises(ValueError, match="view-only"):
        with manager.attachment_mutation(session_id):
            pytest.fail("legacy attachment allowed")
    assert manager.ownership.observe(session_id).turn_status == "idle"


@pytest.fixture
def recording_sessions(session_root, monkeypatch):
    from core.agent import base, bootstrap
    from core.agent.context_assembler import ContextAssembler

    assemblies = []
    turn_contexts = []
    model_calls = []
    assemble = ContextAssembler.assemble

    def record_assembly(self):
        context = assemble(self)
        assemblies.append(context)
        return context

    class Graph:
        async def astream(self, payload, **kwargs):
            model_calls.append(payload["messages"][-1].content)
            yield "custom", {}

    class RecordingAgent(base.BaseAgent):
        def __init__(self, model, agent_config, history_policy):
            turn_contexts.append(agent_config.context)
            super().__init__(model, agent_config, history_policy)

    monkeypatch.setattr(ContextAssembler, "assemble", record_assembly)
    monkeypatch.setattr(base, "create_agent", lambda **kwargs: Graph())
    monkeypatch.setattr(bootstrap, "BaseAgent", RecordingAgent)
    procedures = bootstrap._materialize_procedures(session_root.parent)
    factories = bootstrap.build_agent_factory(procedures)

    def manager():
        return SessionManager(session_root, factories)

    return manager, assemblies, turn_contexts, model_calls


async def test_context_survives_edit_delete_and_warm_switch(tmp_path, recording_sessions):
    new_manager, assemblies, turn_contexts, model_calls = recording_sessions
    manager = new_manager()
    other_id, _ = manager.create_session("standalone")
    assemblies.clear()
    project = tmp_path / "project"
    project.mkdir()
    source = project / "LUNA.md"
    source.write_text("old")
    session_id, session = manager.create_session("standalone", project)
    (first_context,) = assemblies
    session.run_turn("first")
    await session.wait_turn()
    source.write_text("edited")
    session.run_turn("edited")
    await session.wait_turn()
    source.unlink()
    assert manager.get_session(other_id) is not None
    resumed = manager.get_session(session_id)
    resumed.run_turn("deleted")
    await resumed.wait_turn()
    assert model_calls == ["first", "edited", "deleted"]
    assert len(assemblies) == 1
    assert first_context.memory[0].content == "old"
    assert all(context is first_context for context in turn_contexts)
    await manager.close()


async def test_cold_resume_and_rebind_use_bound_workspace(tmp_path, recording_sessions):
    new_manager, assemblies, turn_contexts, model_calls = recording_sessions
    project = tmp_path / "project"
    project.mkdir()
    source = project / "LUNA.md"
    source.write_text("old")
    first = new_manager()
    session_id, _ = first.create_session("standalone", project)
    await first.close()
    source.write_text("edited")
    second = new_manager()
    resumed = second.get_session(session_id)
    assert len(assemblies) == 1
    resumed.run_turn("cold")
    await resumed.wait_turn()
    other = tmp_path / "other"
    other.mkdir()
    (other / "LUNA.md").write_text("other")
    await second.rebind(session_id, other)
    assert len(assemblies) == 2
    resumed.run_turn("rebound")
    await resumed.wait_turn()
    assert [context.memory[0].content for context in assemblies] == ["old", "edited", "other"]
    assert turn_contexts == assemblies[1:]
    assert model_calls == ["cold", "rebound"]
    await second.close()
