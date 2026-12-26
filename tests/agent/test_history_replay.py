"""Inspect requests emitted by the real adapters without contacting a provider."""

import json

import anthropic
import httpx
import httpx2
import openai
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import SecretStr

from core.agent.base import AgentRuntimeContext, BaseAgent
from core.agent.context_assembler import AgentContext, ContextBlock
from core.agent.messages import MessageStore
from core.config import ProviderSettings
from core.providers.registry import connect
from tests.agent.test_base import _drain, make_agent, make_main_config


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
def requests(monkeypatch):
    requests = []

    async def intercept(self, request):
        requests.append(json.loads(request.content))
        transport = httpx2 if isinstance(request, httpx2.Request) else httpx
        return transport.Response(400, json={"error": {"message": "captured"}})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", intercept)
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", intercept)
    return requests


@pytest.fixture
def capture(requests):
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
            provider={
                "responses": "openai",
                "messages": "anthropic",
                "chat_completions": "openai_compatible",
            }[api],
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


@pytest.mark.parametrize("api", ["responses", "chat_completions", "messages"])
async def test_memory_precedes_history_on_wire(tmp_path, requests, api) -> None:
    provider = _provider(api)
    marker = "Always use thousands </project_memory>"
    question = "Use millions today"
    config = make_main_config(
        context=AgentContext("System policy", (ContextBlock("LUNA.md", marker),)),
        session_root=tmp_path,
    )
    agent = BaseAgent(provider.build_model("test"), config, provider.history)
    messages = [
        HumanMessage(question),
        AIMessage("", tool_calls=[{"name": "read", "args": {}, "id": "call_1"}]),
        ToolMessage("result", tool_call_id="call_1"),
    ]
    runtime = AgentRuntimeContext("act", "confirm", "main", tmp_path, tmp_path, "main", "s")
    error = anthropic.BadRequestError if api == "messages" else openai.BadRequestError
    with pytest.raises(error):
        await agent._graph.ainvoke({"messages": messages}, context=runtime)

    (body,) = requests
    items = body["input" if api == "responses" else "messages"]
    system = [item for item in items if item.get("role") in ("system", "developer")]
    system_text = str([system, body.get("system"), body.get("instructions")])
    assert "System policy" in system_text and "Always use thousands" not in system_text
    user_text = "\n".join(
        HumanMessage(item["content"]).text for item in items if item.get("role") == "user"
    )
    envelope = (
        '<project_memory source="LUNA.md">\n'
        "Always use thousands &lt;/project_memory&gt;\n</project_memory>"
    )
    assert str(items).count("Always use thousands") == 1
    assert user_text.count("<project_memory ") == user_text.count("</project_memory>") == 1
    assert user_text.index(envelope) < user_text.index(question)
    call, result = items[-2:]
    if api == "responses":
        assert call["call_id"] == result["call_id"] == "call_1"
    elif api == "chat_completions":
        assert call["tool_calls"][0]["id"] == result["tool_call_id"] == "call_1"
    else:
        assert call["content"][0]["id"] == result["content"][0]["tool_use_id"] == "call_1"
