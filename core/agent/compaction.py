"""Compact MainAgent working history once the token threshold is reached.

This replaces the built-in SummarizationMiddleware. BaseAgent owns history
(`self._messages` + `messages.jsonl`), so compaction runs at the turn boundary
in `run_stream` rather than inside the graph. The summarizer is injected, so
this class does not depend on the LLM or config and does not import `base.py`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately

from core.agent.messages import MessageStore

# Compress the given messages into summary text (one LLM call in production).
Summarizer = Callable[[list[BaseMessage]], Awaitable[str]]


class HistoryCompactor:
    """Compress the older part of history when the token threshold is exceeded.

    Compact once, then reuse the stored summary. The working copy becomes
    `[summary, *tail]`. `messages.jsonl` gets a summary marker plus a `head`
    pointer via `MessageStore.append_summary`; the raw log stays append-only.
    """

    def __init__(
        self,
        store: MessageStore,
        summarizer: Summarizer,
        *,
        trigger_tokens: int = 70_000,
        keep_messages: int = 30,  # roughly the last 2-3 substantive turns
    ) -> None:
        self._store = store
        self._summarize = summarizer
        self._trigger_tokens = trigger_tokens
        self._keep_messages = keep_messages

    async def maybe_compact(self, messages: list[BaseMessage]) -> list[BaseMessage]:
        """Return compacted history `[summary, *tail]`, or the original if under the threshold."""
        if count_tokens_approximately(messages) < self._trigger_tokens:
            return messages

        split = self._safe_split_index(messages)
        if split <= 0:
            return messages  # the tail already covers the whole history

        head, tail = messages[:split], messages[split:]
        summary_text = await self._summarize(head)
        summary_msg = HumanMessage(content=f"[Previous conversation summary]\n{summary_text}")

        # head is the index in log message records where the retained tail starts.
        # Count from message_count (summary markers are excluded), not len(messages):
        # after a previous compaction, messages[0] is a summary that is not a log record.
        self._store.append_summary(summary_msg, head=self._store.message_count - len(tail))
        return [summary_msg, *tail]

    def _safe_split_index(self, messages: list[BaseMessage]) -> int:
        """Start of the tail: the last keep messages, never beginning with a ToolMessage.

        Otherwise its `AIMessage(tool_calls)` would go into the summary and leave an
        orphaned tool result, which the model rejects. Move the boundary back while
        the first tail item is a ToolMessage so the AI/Tool pair stays together.
        """
        split = max(0, len(messages) - self._keep_messages)
        while split > 0 and isinstance(messages[split], ToolMessage):
            split -= 1
        return split
