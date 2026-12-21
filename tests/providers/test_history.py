"""History behavior follows the session protocol, including compatible endpoints."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import SecretStr

from core.config import ProviderSettings
from core.providers.history import ResponsesHistoryPolicy
from core.providers.registry import connect


@pytest.mark.parametrize(
    "name,api",
    [
        ("openai", "responses"),
        ("openai_compatible", "responses"),
        ("openai_compatible", "chat_completions"),
        ("openrouter", "chat_completions"),
        ("ollama", "chat_completions"),
        ("anthropic", "messages"),
    ],
)
def test_provider_history(name, api):
    settings = ProviderSettings(
        provider=name,
        api_type=api,
        base_url="https://test.invalid",
        credential_url="https://test.invalid",
        api_key=SecretStr("test"),
    )
    provider = connect(settings)
    blocks = [
        {"type": "reasoning", "id": "rs_1"},
        {"type": "output_text", "id": "msg_1", "text": "done", "phase": "final_answer"},
        {"type": "function_call", "id": "fc_1", "call_id": "call_1"},
        {"type": "function_call", "id": "fc_2"},
        {"type": "thinking", "signature": "keep"},
        {"type": "unknown", "id": "msg_2"},
        {"type": "text", "id": "foreign", "text": "keep"},
        "plain",
    ]
    live = [
        AIMessage(content=blocks, id="graph", response_metadata={"object": "response"}),
        ToolMessage(content="error", status="error", tool_call_id="call_1"),
    ]
    original = [m.model_copy(deep=True) for m in live]
    policy = provider.history
    saved = policy.for_storage(live)
    replayed = policy.for_replay(saved)
    assert live == original
    assert saved[0].content == original[0].content[1:]
    expected = original[0].content[1:]
    if api == "responses":
        expected = [
            {"type": "output_text", "text": "done", "phase": "final_answer"},
            {"type": "function_call", "call_id": "call_1"},
            *expected[2:],
        ]
    assert replayed == [original[0].model_copy(update={"content": expected}), original[1]]
    assert policy.for_storage(saved) == saved
    assert policy.for_replay(replayed) == replayed


def test_storage_and_replay_leave_their_inputs_intact() -> None:
    policy = ResponsesHistoryPolicy()
    answer = {"type": "text", "text": "done", "id": "msg_1"}
    live = AIMessage(
        content=[{"type": "reasoning", "id": "rs_1"}, answer],
        response_metadata={"object": "response"},
        tool_calls=[{"name": "read", "args": {}, "id": "call_1"}],
    )
    [saved] = policy.for_storage([live])
    [replayed] = policy.for_replay([saved])

    assert live.content[0]["type"] == "reasoning"
    assert saved.content == [answer]
    assert saved.content[0]["id"] == "msg_1"
    assert replayed.content == [{"type": "text", "text": "done"}]
    assert replayed.tool_calls == saved.tool_calls == live.tool_calls


def test_plain_messages_pass_through_unchanged() -> None:
    policy = ResponsesHistoryPolicy()
    messages = [AIMessage(content="just text"), HumanMessage(content="hi")]
    assert policy.for_replay(policy.for_storage(messages)) == messages
