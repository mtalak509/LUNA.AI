"""
Unit tests for `AgentConfig`/`AgentRuntimeContext` structures and `run_stream`.

No network and no live LLM: `run_stream` logic is checked against a substituted
graph (`_FakeGraph`) that yields predetermined stream events or raises
`GraphRecursionError`. The only network test — `test_default_model_single_call` —
is marked `integration` and excluded by default.
"""

from __future__ import annotations

import asyncio
import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langgraph.errors import GraphRecursionError

from core.agent.base import (
    DEFAULT_RECURSION_LIMIT,
    AgentConfig,
    AgentRuntimeContext,
    BaseAgent,
    StreamEvent,
)
from core.agent.context_assembler import AgentContext
from core.agent.messages import MessageStore
from core.providers.history import ResponsesHistoryPolicy


def make_main_config(**overrides) -> AgentConfig:
    """MainAgent-конфиг по умолчанию; отдельные поля переопределяются через overrides."""
    params = dict(
        context=AgentContext("# main agent"),
        tool_pool=[],
        namespace="main",
        workspace_path=Path("/session/workspace"),
        session_root=Path("/session"),
        agent_scope="main",
    )
    params.update(overrides)
    return AgentConfig(**params)


# --- AgentConfig --------------------------------------------------------------------


def test_agent_config_is_frozen() -> None:
    """frozen=True: атрибут нельзя переназначить после сборки (граф строится по нему один раз)."""
    config = make_main_config()
    with pytest.raises(dataclasses.FrozenInstanceError):
        config.agent_scope = "subagent"  # type: ignore[misc]


def test_agent_config_defaults() -> None:
    config = make_main_config()
    assert config.is_subagent is False
    assert config.response_format is None


def test_agent_config_holds_all_fields() -> None:
    pool = [object()]
    config = make_main_config(
        context=AgentContext("# sub"),
        tool_pool=pool,
        namespace="subagent.worker.run1",
        agent_scope="subagent",
        is_subagent=True,
        response_format=object(),  # плейсхолдер ToolStrategy(ResultModel)
    )
    assert config.context == AgentContext("# sub")
    assert config.tool_pool is pool
    assert config.namespace == "subagent.worker.run1"
    assert config.agent_scope == "subagent"
    assert config.is_subagent is True
    assert config.response_format is not None


# --- AgentRuntimeContext ------------------------------------------------------------


def test_runtime_context_holds_modes_and_static() -> None:
    """Контекст хода несёт динамику (режимы) + продублированную статику для тулов/mw."""
    ctx = AgentRuntimeContext(
        permission_mode="plan",
        decision_mode="confirm",
        namespace="main",
        workspace_path=Path("/session/workspace"),
        session_root=Path("/session"),
        agent_scope="main",
        session_id="s1",
    )
    assert ctx.permission_mode == "plan"
    assert ctx.decision_mode == "confirm"
    assert ctx.namespace == "main"
    assert ctx.workspace_path == Path("/session/workspace")
    assert ctx.agent_scope == "main"
    assert ctx.session_id == "s1"


def test_runtime_context_is_mutable() -> None:
    """Не frozen: run_stream (2.2) пересобирает контекст на каждый ход; режим можно сменить."""
    ctx = AgentRuntimeContext(
        permission_mode="plan",
        decision_mode="confirm",
        namespace="main",
        workspace_path=Path("/session/workspace"),
        session_root=Path("/session"),
        agent_scope="main",
        session_id="s1",
    )
    ctx.permission_mode = "act"  # не должно падать
    assert ctx.permission_mode == "act"


@pytest.mark.integration
async def test_default_model_single_call() -> None:
    from core.config import get_config, require_default
    from core.providers.registry import resolve

    cfg = get_config()
    binding = require_default(cfg)
    model = resolve(cfg, binding).build_model(binding.model_id)
    msg = await model.ainvoke([HumanMessage("Reply with exactly one word: ping")])
    assert msg.text.strip()


async def test_standard_stream_and_converter(tmp_path):
    from langchain_openai.chat_models import base

    converter = base._convert_responses_chunk_to_generation_chunk
    assert converter.__module__ == base.__name__
    chunk = AIMessageChunk(content="ok")
    agent = make_agent(tmp_path, events=[("messages", (chunk, {}))])
    events = await _drain(agent)
    assert events[0].data[0] is chunk
    assert base._convert_responses_chunk_to_generation_chunk is converter


# --- run_stream на подменённом графе (без сети) -------------------------------------


class _FakeGraph:
    """Подмена скомпилированного create_agent-графа.

    `astream` либо отдаёт заранее заданные `(mode, data)` события, либо бросает
    исключение (для проверки перехвата `recursion_limit`). Запоминает аргументы
    последнего вызова, чтобы тест мог проверить, что run_stream подаёт полную историю
    и корректный контекст хода.
    """

    def __init__(self, events=None, raises=None) -> None:
        self._events = events or []
        self._raises = raises
        self.last_payload = None
        self.last_kwargs = None

    async def astream(self, payload, **kwargs):
        self.last_payload = payload
        self.last_kwargs = kwargs
        if self._raises is not None:
            raise self._raises
        for item in self._events:
            yield item


def make_agent(
    tmp_path, *, is_subagent=False, namespace="main", events=None, raises=None, policy=None
) -> BaseAgent:
    """BaseAgent with a working zone in tmp_path and the graph replaced by `_FakeGraph`.

    __init__ builds the real graph (offline-safe), then we replace it with a fake —
    we test run_stream logic, not create_agent.
    """
    config = AgentConfig(
        context=AgentContext("# test"),
        tool_pool=[],
        namespace=namespace,
        workspace_path=tmp_path,
        session_root=tmp_path,
        agent_scope="subagent" if is_subagent else "main",
        is_subagent=is_subagent,
    )
    agent = BaseAgent(
        FakeListChatModel(responses=["ok"]), config, policy or ResponsesHistoryPolicy()
    )
    agent._graph = _FakeGraph(events=events, raises=raises)
    return agent


async def _drain(agent: BaseAgent) -> list[StreamEvent]:
    """Прогнать один ход и собрать все события стрима."""
    return [
        ev
        async for ev in agent.run_stream(
            "hi", permission_mode="act", decision_mode="accept_all", session_id="dev"
        )
    ]


def _sample_events() -> list[tuple]:
    """Типовой выхлоп одного хода: токен (messages) + готовое сообщение (updates) + custom."""
    return [
        ("messages", (AIMessageChunk(content="he"), {"langgraph_node": "model"})),
        ("updates", {"model": {"messages": [AIMessage(content="hello")]}}),
        ("custom", {"status": "working"}),
    ]


async def test_run_stream_tags_every_event_with_namespace(tmp_path) -> None:
    """Каждое событие обёрнуто в StreamEvent и помечено namespace своего агента."""
    agent = make_agent(tmp_path, namespace="main", events=_sample_events())

    events = await _drain(agent)

    assert all(isinstance(e, StreamEvent) for e in events)
    assert all(e.namespace == "main" for e in events)
    # Порядок и режимы сохранены как пришли из astream.
    assert [e.mode for e in events] == ["messages", "updates", "custom"]


async def test_run_stream_appends_updates_not_tokens(tmp_path) -> None:
    """В историю попадают только готовые сообщения из updates (model/tools), не токены."""
    agent = make_agent(tmp_path, events=_sample_events())

    await _drain(agent)

    # Рабочая копия: входной Human + произведённый AI; токен и custom НЕ дописаны.
    assert len(agent._messages) == 2
    assert isinstance(agent._messages[0], HumanMessage) and agent._messages[0].content == "hi"
    assert isinstance(agent._messages[1], AIMessage) and agent._messages[1].content == "hello"

    # То же зеркалится в durable-журнал и переживает перезагрузку из jsonl.
    reloaded = MessageStore(tmp_path).load()
    assert [type(m).__name__ for m in reloaded] == ["HumanMessage", "AIMessage"]
    assert reloaded[0].content == "hi"
    assert reloaded[1].content == "hello"


async def test_run_stream_feeds_full_history_and_turn_context(tmp_path) -> None:
    """astream получает всю рабочую копию + свежий контекст хода с режимами и лимитом."""
    agent = make_agent(tmp_path, events=[])  # пустой стрим — важны только аргументы вызова

    await _drain(agent)

    fake = agent._graph
    # Подаётся именно рабочая копия с уже добавленным входным сообщением.
    assert fake.last_payload["messages"] is agent._messages
    assert any(
        isinstance(m, HumanMessage) and m.content == "hi" for m in fake.last_payload["messages"]
    )

    ctx = fake.last_kwargs["context"]
    assert ctx.permission_mode == "act"
    assert ctx.decision_mode == "accept_all"
    assert ctx.namespace == "main"
    assert fake.last_kwargs["stream_mode"] == ["messages", "updates", "custom"]
    assert fake.last_kwargs["config"]["recursion_limit"] == DEFAULT_RECURSION_LIMIT


async def test_run_stream_catches_recursion_limit(tmp_path) -> None:
    """Превышение recursion_limit не роняет процесс — отдаётся событие mode='error'."""
    agent = make_agent(tmp_path, raises=GraphRecursionError("limit"))

    events = await _drain(agent)  # не должно бросать наружу

    assert len(events) == 1
    assert events[0].mode == "error"
    assert events[0].namespace == "main"
    assert events[0].data["limit"] == DEFAULT_RECURSION_LIMIT


class _OpenAIShapeError(Exception):
    """Минимальная форма openai.APIStatusError для duck-typing в run_stream."""

    status_code = 404


async def test_run_stream_maps_model_unavailable_404_to_error_event(tmp_path) -> None:
    """vLLM/GPUStack 404 на рестарте модели отдаётся UI как стабильная ошибка."""
    exc = _OpenAIShapeError("Model not found or no running instances available")
    agent = make_agent(tmp_path, raises=exc)

    events = await _drain(agent)  # не должно бросать наружу

    assert len(events) == 1
    assert events[0].mode == "error"
    assert events[0].namespace == "main"
    assert events[0].data == {
        "code": "model_unavailable",
        "error": "Модель недоступна. Восстановите подключение или начните новую сессию.",
    }


async def test_failed_turn_logs_only_safe_diagnostics(tmp_path, caplog) -> None:
    import httpx
    from openai import BadRequestError

    response = httpx.Response(400, request=httpx.Request("POST", "https://example.org/private"))
    exc = BadRequestError(
        "secret prompt", response=response, body={"code": "invalid_value", "param": "input[42]"}
    )
    with pytest.raises(RuntimeError, match="session model"):
        await _drain(make_agent(tmp_path, raises=exc))
    assert "BadRequestError" in caplog.text
    assert "status=400" in caplog.text
    assert "invalid_value" in caplog.text
    assert "item=input[42]" in caplog.text
    assert "secret prompt" not in caplog.text
    assert "example.org" not in caplog.text


async def test_run_stream_reraises_unexpected_errors(tmp_path, caplog) -> None:
    class UnexpectedError(RuntimeError):
        code = "private_value"
        status_code = "private_value"
        param = "input[3].private_value"

    agent = make_agent(tmp_path, raises=UnexpectedError("boom"))

    with pytest.raises(RuntimeError, match="session model") as error:
        await _drain(agent)
    assert "boom" not in str(error.value)
    assert "private_value" not in caplog.text
    assert "boom" not in caplog.text


# --- reasoning не персистится в канон ----------------------------------------


def _ai_with_reasoning(text: str = "answer") -> AIMessage:
    """AIMessage в формате responses/v1: reasoning-блок + текстовый блок в content-листе."""
    return AIMessage(
        content=[
            {"type": "reasoning", "content": [{"type": "reasoning_text", "text": "думаю..."}]},
            {"type": "text", "text": text},
        ]
    )


def test_resume_replays_responses_without_orphaned_item_ids(tmp_path) -> None:
    from langchain_core.messages import ToolMessage

    store = MessageStore(tmp_path)
    call = {
        "type": "function_call",
        "id": "fc_old",
        "name": "shell",
        "arguments": "{}",
        "call_id": "call_1",
    }
    answer = {"type": "text", "id": "msg_old", "text": "Done", "phase": "final_answer"}
    store.append(
        [
            AIMessage(
                content=[call],
                response_metadata={"object": "response"},
                tool_calls=[{"name": "shell", "args": {}, "id": "call_1"}],
            ),
            ToolMessage(content="error", tool_call_id="call_1", status="error"),
            AIMessage(content=[answer], id="resp_old", response_metadata={"object": "response"}),
        ]
    )
    restored = make_agent(tmp_path)._messages
    assert restored[0].content == [{k: v for k, v in call.items() if k != "id"}]
    assert restored[0].tool_calls[0]["id"] == restored[1].tool_call_id == "call_1"
    assert restored[2].id == "resp_old"
    assert restored[2].content == [{"type": "text", "text": "Done", "phase": "final_answer"}]
    assert store.load()[2].content == [answer]


def test_non_responses_history_keeps_block_ids(tmp_path) -> None:
    block = {"type": "text", "text": "hi", "id": "msg_other"}
    MessageStore(tmp_path).append([AIMessage(content=[block])])
    assert make_agent(tmp_path)._messages[0].content == [block]


async def test_run_stream_does_not_persist_reasoning(tmp_path) -> None:
    """Reasoning из updates не попадает ни в рабочую копию, ни в messages.jsonl."""
    agent = make_agent(
        tmp_path,
        events=[("updates", {"model": {"messages": [_ai_with_reasoning("done")]}})],
    )

    await _drain(agent)

    # Рабочая копия: Human + AI без reasoning-блока.
    ai = agent._messages[1]
    assert [b["type"] for b in ai.content] == ["text"]

    # И в durable-журнале reasoning отсутствует после reload.
    reloaded = MessageStore(tmp_path).load()
    persisted_ai = reloaded[1]
    assert all(b.get("type") != "reasoning" for b in persisted_ai.content)


# --- final_text: summary субагента для обработчика делегации --------------


def test_final_text_returns_last_aimessage_text(tmp_path) -> None:
    """final_text отдаёт текст последнего AIMessage рабочей копии."""
    agent = make_agent(tmp_path)
    agent._messages = [
        HumanMessage(content="hi"),
        AIMessage(content="первый"),
        HumanMessage(content="ещё"),
        AIMessage(content="итог субагента"),
    ]
    assert agent.final_text == "итог субагента"


def test_final_text_skips_trailing_non_ai(tmp_path) -> None:
    """Сканирование с конца находит последний AIMessage даже если финал — не он."""
    agent = make_agent(tmp_path)
    agent._messages = [AIMessage(content="ответ"), HumanMessage(content="реплика")]
    assert agent.final_text == "ответ"


def test_final_text_empty_when_no_aimessage(tmp_path) -> None:
    """Пустая история / нет AIMessage → пустая строка (не падение)."""
    agent = make_agent(tmp_path)
    agent._messages = []
    assert agent.final_text == ""
    agent._messages = [HumanMessage(content="hi")]
    assert agent.final_text == ""


async def test_subagent_has_no_store_but_keeps_in_memory_history(tmp_path) -> None:
    """Субагент эфемерен: durable-журнала нет, но рабочая копия в памяти растёт."""
    agent = make_agent(
        tmp_path,
        is_subagent=True,
        namespace="subagent.worker.run1",
        events=[("updates", {"model": {"messages": [AIMessage(content="done")]}})],
    )

    assert agent._store is None
    assert agent._messages == []  # холодный контекст на старте

    events = await _drain(agent)

    # История в памяти наполнилась, но на диск ничего не ушло.
    assert any(isinstance(m, AIMessage) and m.content == "done" for m in agent._messages)
    assert not (tmp_path / ".runtime" / "messages.jsonl").exists()
    assert all(e.namespace == "subagent.worker.run1" for e in events)


async def test_completed_write_and_history_survive_cancel(tmp_path, monkeypatch):
    from core.agent.tools import files_tools

    agent = make_agent(tmp_path, events=[])
    wrote = asyncio.Event()

    class WritingGraph:
        async def astream(self, payload, *, context, **kwargs):
            monkeypatch.setattr(
                files_tools, "get_runtime", lambda: SimpleNamespace(context=context)
            )
            await files_tools.write.ainvoke({"path": "result.txt", "content": "saved"})
            yield "updates", {"model": {"messages": [AIMessage(content="written")]}}
            wrote.set()
            await asyncio.Event().wait()

    agent._graph = WritingGraph()
    turn = asyncio.create_task(_drain(agent))
    try:
        await asyncio.wait_for(wrote.wait(), timeout=2)
    finally:
        turn.cancel()
        with pytest.raises(asyncio.CancelledError):
            await turn
    assert (tmp_path / "result.txt").read_text(encoding="utf-8") == "saved"
    assert [message.content for message in MessageStore(tmp_path).load()] == ["hi", "written"]


class BrokenHistory:
    def for_storage(self, messages):
        return messages

    def for_replay(self, messages):
        if messages:
            raise ValueError("private history")
        return messages


def test_history_failure_on_open_is_safe(tmp_path):
    MessageStore(tmp_path).append([HumanMessage("previous")])
    with pytest.raises(RuntimeError, match="history") as failure:
        make_agent(tmp_path, policy=BrokenHistory())
    assert "private history" not in str(failure.value)


@pytest.mark.parametrize("helper", [True, False])
async def test_failed_batch_is_not_saved_or_retried(tmp_path, caplog, helper):
    agent = make_agent(tmp_path, is_subagent=helper, policy=BrokenHistory())

    class Graph:
        async def astream(self, *args, **kwargs):
            yield "updates", {"model": {"messages": [AIMessage("answer")]}}
            pytest.fail("advanced after history failure")

    agent._graph = Graph()
    with pytest.raises(RuntimeError) as failure:
        await _drain(agent)
    assert "private history" not in str(failure.value) + caplog.text
    assert agent._messages == [HumanMessage("hi")]
    assert MessageStore(tmp_path).load() == ([] if helper else agent._messages)
