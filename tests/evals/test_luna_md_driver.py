"""Offline tests using a real session, graph, file tools and journal."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult

from core.agent import base, bootstrap
from core.agent.compaction import HistoryCompactor
from core.agent.tools._hitl import get_hitl_registry
from core.providers.history import DefaultHistoryPolicy
from tests.evals.config import EvalSettings
from tests.evals.luna_md import driver
from tests.evals.luna_md.driver import MemoryDriver


class OfflineModel(FakeMessagesListChatModel):
    inputs: list[list[BaseMessage]] = []

    def bind_tools(self, *args: Any, **kwargs: Any) -> Self:
        return self

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        self.inputs.append(messages)
        if not self.responses:
            raise RuntimeError("offline failure")
        return super()._generate(messages, *args, **kwargs)


def call(name: str, **args: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": name}])


def edit() -> AIMessage:
    return call("edit", path="LUNA.md", old_string="thousands", new_string="millions")


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> OfflineModel:
    fake = OfflineModel(responses=[])
    provider = SimpleNamespace(build_model=lambda _: fake, history=DefaultHistoryPolicy())
    monkeypatch.setattr(bootstrap, "resolve", lambda *_: provider)
    settings = EvalSettings(
        provider="openai", agent_model="offline", judge_model="judge", api_key="test"
    )
    monkeypatch.setattr(driver, "eval_settings", lambda: settings)
    return fake


@pytest.fixture
async def memory(tmp_path: Path, model: OfflineModel) -> AsyncIterator[MemoryDriver]:
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "LUNA.md").write_text("thousands", encoding="utf-8")
    scenario = MemoryDriver.open(tmp_path, workspace)
    try:
        yield scenario
    finally:
        await scenario.close()


async def test_live_instance_and_turn_local_evidence(
    memory: MemoryDriver, model: OfflineModel
) -> None:
    model.responses = [
        edit(),
        AIMessage("saved"),
        AIMessage("agreement one"),
        call("read", path="LUNA.md"),
        AIMessage("read"),
        AIMessage("agreement two"),
        AIMessage("done"),
    ]
    original = memory.session._agent
    query = "report"
    first = await memory.turn("save", approve=True)
    second = await memory.turn(query, compact=True)
    third = await memory.turn(query, compact=True)
    assert not first.errors + second.errors + third.errors
    assert memory.session._agent is original and memory.agents == [original] * 3
    assert first.tool_names == ["edit"] and second.tool_names == ["read"] and not third.tool_names
    assert "millions" in second.tool_calls[0].output
    assert [first.final_text, second.final_text, third.final_text] == ["saved", "read", "done"]
    assert len(memory.summaries) == len(memory.tails) == 2
    assert "agreement one" in memory.summaries[0] and "agreement two" in memory.summaries[1]
    assert "agreement one" in model.inputs[5][-1].text
    assert all(len(tail) == 1 and tail[0].text == query for tail in memory.tails)
    assert len(memory.prefixes) == 5 and len(set(memory.prefixes)) == 1
    assert "thousands" in memory.prefixes[0] == model.inputs[0][1].text
    for run in (first, second, third):
        assert (
            json.loads((run.artifacts / "transcript.json").read_text("utf-8"))["final_text"]
            == run.final_text
        )
        assert (run.artifacts / "evidence.json").is_file()


async def test_driver_denies_and_closes(memory: MemoryDriver, model: OfflineModel) -> None:
    model.responses = [edit(), AIMessage("declined")]
    run = await asyncio.wait_for(memory.turn("save"), 5)
    assert not run.errors and run.tool_names == ["edit"]
    assert memory.resolutions == [False] and not memory.session.is_busy
    assert (run.workspace / "LUNA.md").read_text("utf-8") == "thousands"
    await memory.close()
    assert memory.session._closed


async def test_unexpected_question(memory: MemoryDriver, model: OfflineModel) -> None:
    model.responses = [call("ask_user", question="what?")]
    run = await asyncio.wait_for(memory.turn("ask"), 5)
    assert run.errors and "question" in run.errors[0]
    assert not get_hitl_registry().pending_ids() and not memory.session.is_busy


async def test_failed_turn_restores_patches(memory: MemoryDriver, model: OfflineModel) -> None:
    inject = base.ContextInjectMiddleware.awrap_model_call
    model.responses = [AIMessage("previous")]
    await memory.turn("first")
    model.responses = []
    run = await memory.turn("fail", compact=True)
    assert run.errors and not run.final_text and not memory.session.is_busy
    assert base.HistoryCompactor is HistoryCompactor
    assert base.ContextInjectMiddleware.awrap_model_call is inject


async def test_start_failure_does_not_replay_previous_answer(
    memory: MemoryDriver, model: OfflineModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.responses = [AIMessage("previous")]
    await memory.turn("report")

    def fail(**kwargs: Any) -> None:
        raise RuntimeError("graph unavailable")

    monkeypatch.setattr(base, "create_agent", fail)
    run = await memory.turn("report")
    assert run.errors and not run.final_text and not run.tool_calls
