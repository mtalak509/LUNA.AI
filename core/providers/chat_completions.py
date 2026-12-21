"""Chat Completions adapter that keeps stream identity metadata from concatenating."""

from collections.abc import AsyncIterator, Iterator
from typing import Any

from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk
from langchain_openai import ChatOpenAI

# LangChain merge_dicts concatenates repeated strings. These fields identify one
# completion and must appear once, even when a provider repeats the finish chunk.
_IDENTITY_METADATA = ("finish_reason", "model_name", "system_fingerprint", "service_tier")


def _take_identity_metadata(chunk: ChatGenerationChunk) -> dict[str, Any]:
    held: dict[str, Any] = {}
    info = dict(chunk.generation_info or {})
    metadata = chunk.message.response_metadata
    for key in _IDENTITY_METADATA:
        if key in info:
            held[key] = info.pop(key)
        if key in metadata:
            held[key] = metadata.pop(key)
    chunk.generation_info = info or None
    return held


def _emit_identity_metadata(held: dict[str, Any]) -> ChatGenerationChunk:
    return ChatGenerationChunk(
        message=AIMessageChunk(content=""),
        generation_info=held,
    )


class ChatCompletionsChatOpenAI(ChatOpenAI):
    """Keep the last finish metadata instead of concatenating repeated stream chunks."""

    def _stream(self, *args: Any, **kwargs: Any) -> Iterator[ChatGenerationChunk]:
        held: dict[str, Any] = {}
        for chunk in super()._stream(*args, **kwargs):
            held.update(_take_identity_metadata(chunk))
            yield chunk
        if held:
            yield _emit_identity_metadata(held)

    async def _astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ChatGenerationChunk]:
        held: dict[str, Any] = {}
        async for chunk in super()._astream(*args, **kwargs):
            held.update(_take_identity_metadata(chunk))
            yield chunk
        if held:
            yield _emit_identity_metadata(held)
