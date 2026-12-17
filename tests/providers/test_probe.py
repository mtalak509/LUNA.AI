import asyncio
from unittest.mock import Mock

import httpx
import pytest
from langchain_core.messages import AIMessageChunk, ToolMessage

from core.providers.probe import test_connection as probe


def call(args='{"value":"ping"}', name="echo", id="abc"):
    return AIMessageChunk(
        content="", tool_call_chunks=[{"name": name, "args": args, "id": id, "index": 0}]
    )


@pytest.mark.asyncio
async def test_probe_consent():
    turns = []
    provider = Mock()

    async def stream(messages):
        turns.append(messages)
        if len(turns) == 1:
            yield call('{"value":')
            yield call('"ping"}', None, None)
        else:
            yield AIMessageChunk(content="done")

    provider.build_model.return_value.bind_tools.return_value.astream = stream
    skipped = await probe(provider, "model", confirmed=False)
    assert skipped.status == "skipped"
    provider.build_model.assert_not_called()
    result = await probe(provider, "model", confirmed=True)
    tool_result = turns[1][-1]
    assert isinstance(tool_result, ToolMessage)
    assert tool_result.tool_call_id == "abc" and tool_result.content == "ping"
    assert result.status == "ok"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "first,final",
    [
        (AIMessageChunk(content="hello"), None),
        (call('{"value":"ping"'), None),
        (call(name="other"), None),
        (call(id=""), None),
        (call(), call(id="unexpected")),
        (call(), AIMessageChunk(content=" ")),
    ],
)
async def test_protocol_failures(first, final):
    replies = iter([first, final])
    provider = Mock()

    async def stream(messages):
        yield next(replies)

    provider.build_model.return_value.bind_tools.return_value.astream = stream
    assert (await probe(provider, "model", confirmed=True)).status == "tool_error"


@pytest.mark.asyncio
async def test_error_redaction_and_cancellation():
    provider = Mock()
    provider.build_model.side_effect = httpx.ConnectError("secret")
    result = await probe(provider, "model", confirmed=True)
    assert result.status == "network_error" and "secret" not in repr(result)
    provider.build_model.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await probe(provider, "model", confirmed=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("second_id", ["abc", "other"])
async def test_streamed_call_identity(second_id):
    turns = []
    provider = Mock()

    async def stream(messages):
        turns.append(list(messages))
        if len(turns) == 1:
            yield call('{"value":')
            yield call('"ping"}', None, second_id)
        else:
            yield AIMessageChunk(content="done")

    provider.build_model.return_value.bind_tools.return_value.astream = stream
    result = await probe(provider, "model", confirmed=True)
    if second_id == "abc":
        assert result.status == "ok" and turns[1][-1].tool_call_id == "abc"
    else:
        assert result.status == "tool_error" and len(turns) == 1
