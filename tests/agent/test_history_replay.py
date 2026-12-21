"""Inspect requests emitted by the real adapters without contacting a provider."""

import json

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import SecretStr

from core.agent.messages import MessageStore
from core.config import ProviderSettings
from core.providers.registry import connect
from tests.agent.test_base import _drain, make_agent


def _calls(*ids):
    return AIMessage(
        content=[
            {
                "type": "function_call",
                "name": "read",
                "arguments": "{}",
                "id": f"fc_{i}",
                "call_id": f"call_{i}",
            }
            for i in ids
        ],
        tool_calls=[{"name": "read", "args": {}, "id": f"call_{i}"} for i in ids],
        response_metadata={"object": "response"},
    )


def _answer():
    return AIMessage(
        content=[{"type": "text", "text": "Done", "id": "msg_1", "phase": "final_answer"}],
        response_metadata={"object": "response"},
    )


@pytest.fixture
def capture(monkeypatch):
    requests = []

    async def intercept(self, request):
        requests.append(json.loads(request.content))
        return httpx.Response(400, json={"error": {"message": "captured"}})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", intercept)

    async def send(model, history):
        with pytest.raises(openai.BadRequestError):
            await model.ainvoke([*history, HumanMessage("Next question")])
        (body,) = requests
        requests.clear()
        return body

    return send


def _provider(api):
    root = "https://test.invalid/v1"
    return connect(
        ProviderSettings(
            provider="openai" if api == "responses" else "openai_compatible",
            base_url=root,
            credential_url=root,
            api_type=api,
            api_key=SecretStr("test"),
        )
    )


@pytest.mark.parametrize("api", ["responses", "chat_completions"])
async def test_reopen_preserves_request_except_response_item_ids(tmp_path, capture, api):
    provider = _provider(api)
    model = provider.build_model("test")
    store = MessageStore(tmp_path)
    store.append(
        [
            HumanMessage("Start"),
            _calls(1),
            ToolMessage(content="failed", status="error", tool_call_id="call_1"),
            _answer(),
        ]
    )
    journal = tmp_path / ".runtime/messages.jsonl"
    before = journal.read_bytes()
    raw = await capture(model, store.load())
    agent = make_agent(tmp_path, policy=provider.history)
    body = await capture(model, agent._messages)
    assert journal.read_bytes() == before
    if api == "responses":
        _, call, result, answer, question = body["input"]
        assert raw["input"][1].pop("id") == "fc_1"
        assert raw["input"][3].pop("id") == "msg_1"
        assert call["call_id"] == result["call_id"] == "call_1"
        assert result["output"] == "failed"
        assert answer["phase"] == "final_answer"
        assert answer["content"][0]["text"] == "Done"
    else:
        _, call, result, answer, question = body["messages"]
        assert call["tool_calls"][0]["id"] == result["tool_call_id"] == "call_1"
        assert result["content"] == "failed"
        assert "Done" in str(answer["content"])
    assert question["role"] == "user"
    assert question["content"] == "Next question"
    assert body == raw


async def test_completed_updates_match_reopened_request(tmp_path, capture):
    provider = _provider("responses")
    model = provider.build_model("test")
    calls = _calls(1, 2)
    calls.content.insert(0, {"type": "reasoning", "id": "rs_1"})
    batches = [
        ("model", [calls]),
        (
            "tools",
            [
                ToolMessage(content="failed", status="error", tool_call_id="call_2"),
                ToolMessage(content="ok", tool_call_id="call_1"),
            ],
        ),
        ("model", [_calls(3)]),
        ("tools", [ToolMessage(content="ok", tool_call_id="call_3")]),
        ("model", [_answer()]),
    ]
    events = [("updates", {source: {"messages": messages}}) for source, messages in batches]
    agent = make_agent(tmp_path, events=events, policy=provider.history)
    streamed = await _drain(agent)
    assert streamed[0].data["model"]["messages"][0].content[0]["id"] == "rs_1"
    saved = MessageStore(tmp_path).load()
    assert [b["id"] for b in saved[1].content] == ["fc_1", "fc_2"]
    assert saved[-1].content[0]["id"] == "msg_1"
    reopened = make_agent(tmp_path, policy=provider.history)
    body = await capture(model, agent._messages)
    assert body == await capture(model, reopened._messages)
    items = body["input"]
    assert [i["call_id"] for i in items if "call_id" in i] == [
        "call_1",
        "call_2",
        "call_2",
        "call_1",
        "call_3",
        "call_3",
    ]
    assert all("id" not in item for item in items)


async def test_recovered_call_survives_compaction_and_reopen(tmp_path):
    from core.agent.compaction import HistoryCompactor

    store = MessageStore(tmp_path)
    store.append([HumanMessage("Old"), AIMessage("Earlier"), _calls(1)])
    store.recover_tail()
    policy = _provider("responses").history
    agent = make_agent(tmp_path, policy=policy)

    async def summarize(messages):
        assert [m.content for m in messages] == ["Old", "Earlier"]
        return "summary"

    compactor = HistoryCompactor(agent._store, summarize, trigger_tokens=1, keep_messages=1)
    compacted = await compactor.maybe_compact(agent._messages)
    reopened = make_agent(tmp_path, policy=policy)
    assert reopened._messages == compacted
    _, call, result = compacted
    assert "id" not in call.content[0]
    assert call.tool_calls[0]["id"] == result.tool_call_id == "call_1"
    assert store.load()[1].content[0]["id"] == "fc_1"
