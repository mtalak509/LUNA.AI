"""Chat Completions streaming must keep identity metadata intact after chunk merge."""

import json

import httpx
import pytest
import respx
from pydantic import SecretStr

from core.config import provider_defaults
from core.providers.registry import connect


def _sse(chunks: list[dict]) -> httpx.Response:
    body = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=body.encode())


def _chunk(
    delta: dict,
    finish_reason: str | None,
    *,
    usage: dict | None = None,
    service_tier: str | None = None,
) -> dict:
    payload: dict = {
        "id": "chatcmpl-test",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "vendor/model",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }
    if usage is not None:
        payload["usage"] = usage
    if service_tier is not None:
        payload["service_tier"] = service_tier
    return payload


async def _aggregate(model, prompt: str = "hi"):
    aggregate = None
    async for chunk in model.astream(prompt):
        aggregate = chunk if aggregate is None else aggregate + chunk
    assert aggregate is not None
    return aggregate


def _model():
    defaults = provider_defaults("openrouter")
    settings = defaults.model_copy(
        update={"api_key": SecretStr("sample"), "credential_url": defaults.base_url}
    )
    return connect(settings).build_model("vendor/model"), settings


@respx.mock
async def test_repeated_finish_chunk_does_not_concatenate_identity_metadata():
    model, settings = _model()
    respx.post(settings.base_url + "/chat/completions").mock(
        return_value=_sse(
            [
                _chunk({"role": "assistant", "content": "ok"}, None),
                _chunk({}, "stop"),
                _chunk(
                    {},
                    "stop",
                    usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                    service_tier="default",
                ),
            ]
        )
    )

    message = await _aggregate(model)

    assert message.content == "ok"
    assert message.response_metadata["finish_reason"] == "stop"
    assert message.response_metadata["model_name"] == "vendor/model"
    assert message.response_metadata["service_tier"] == "default"


@respx.mock
async def test_single_finish_chunk_keeps_identity_metadata():
    model, settings = _model()
    respx.post(settings.base_url + "/chat/completions").mock(
        return_value=_sse(
            [
                _chunk({"role": "assistant", "content": "ok"}, None),
                _chunk({}, "stop"),
            ]
        )
    )

    message = await _aggregate(model)

    assert message.content == "ok"
    assert message.response_metadata["finish_reason"] == "stop"
    assert message.response_metadata["model_name"] == "vendor/model"


@respx.mock
@pytest.mark.parametrize("finish_reason", ["stop", "tool_calls"])
async def test_tool_or_stop_finish_reason_is_not_repeated(finish_reason):
    model, settings = _model()
    respx.post(settings.base_url + "/chat/completions").mock(
        return_value=_sse(
            [
                _chunk({"role": "assistant", "content": ""}, finish_reason),
                _chunk({}, finish_reason),
            ]
        )
    )

    message = await _aggregate(model)

    assert message.response_metadata["finish_reason"] == finish_reason
    assert message.response_metadata["model_name"] == "vendor/model"


@respx.mock
async def test_repeated_tool_call_finish_keeps_aggregated_tool_call():
    model, settings = _model()
    respx.post(settings.base_url + "/chat/completions").mock(
        return_value=_sse(
            [
                _chunk(
                    {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "type": "function",
                                "function": {"name": "ls", "arguments": ""},
                            }
                        ],
                    },
                    None,
                ),
                _chunk(
                    {"tool_calls": [{"index": 0, "function": {"arguments": "{}"}}]},
                    None,
                ),
                _chunk({}, "tool_calls"),
                _chunk(
                    {},
                    "tool_calls",
                    usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                ),
            ]
        )
    )

    message = await _aggregate(model)

    assert message.response_metadata["finish_reason"] == "tool_calls"
    assert message.response_metadata["model_name"] == "vendor/model"
    assert message.tool_calls == [{"name": "ls", "args": {}, "id": "call_1", "type": "tool_call"}]
