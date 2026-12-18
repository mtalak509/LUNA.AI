"""Consent-gated synthetic provider tool round trip."""

import json
from dataclasses import dataclass

import anthropic
import httpx
import openai
from langchain_core.messages import AIMessageChunk, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import tool

from core.providers.base import BaseProvider


@dataclass(frozen=True)
class ProbeResult:
    status: str
    message: str


@tool
def echo(value: str) -> str:
    """Return the supplied value."""
    return value


async def _reply(model: Runnable, messages: list[BaseMessage]) -> AIMessageChunk | None:
    result = None
    streamed_id = None
    async for chunk in model.astream(messages):
        if not isinstance(chunk, AIMessageChunk):
            return None
        for part in chunk.tool_call_chunks:
            if call_id := part.get("id"):
                if streamed_id is not None and streamed_id != call_id:
                    return None
                streamed_id = call_id
        result = chunk if result is None else result + chunk
    return result


async def test_connection(provider: BaseProvider, model_id: str, *, confirmed: bool) -> ProbeResult:
    if not confirmed:
        return ProbeResult("skipped", "Connection test skipped.")
    invalid = ProbeResult("tool_error", "The model did not complete the requested tool exchange.")
    messages: list[BaseMessage] = [
        HumanMessage(content="Call echo once with value 'ping', then acknowledge its result.")
    ]
    try:
        model = provider.build_model(model_id).bind_tools([echo])
        reply = await _reply(model, messages)
        if reply is None or len(reply.tool_call_chunks) != 1 or reply.invalid_tool_calls:
            return invalid
        call = reply.tool_call_chunks[0]
        call_id = call.get("id")
        if call.get("name") != echo.name or not call_id or not call_id.strip():
            return invalid
        try:
            args = json.loads(call.get("args") or "")
        except ValueError:
            return invalid
        if args != {"value": "ping"}:
            return invalid
        messages.extend([reply, ToolMessage(content=echo.invoke(args), tool_call_id=call_id)])
        final = await _reply(model, messages)
        if (
            final is None
            or final.tool_call_chunks
            or final.invalid_tool_calls
            or not final.text.strip()
        ):
            return invalid
    except (openai.APIConnectionError, anthropic.APIConnectionError, httpx.RequestError, OSError):
        return ProbeResult("network_error", "Cannot reach the provider. Check the endpoint.")
    except Exception as exc:
        status = getattr(exc, "status_code", None) or getattr(
            getattr(exc, "response", None), "status_code", None
        )
        if status in (401, 403):
            return ProbeResult("auth_error", "Check the provider credentials and permissions.")
        if isinstance(exc, NotImplementedError):
            return invalid
        return ProbeResult("model_error", "The provider could not run the selected model.")
    return ProbeResult("ok", "Connection and tool calling verified.")
