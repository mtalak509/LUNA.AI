"""Stateless transformations for completed updates and journal replay."""

from typing import Protocol

from langchain_core.messages import AIMessage, BaseMessage


class HistoryPolicy(Protocol):
    """Preserve order and cardinality without modifying the input messages."""

    def for_storage(self, messages: list[BaseMessage]) -> list[BaseMessage]: ...

    def for_replay(self, messages: list[BaseMessage]) -> list[BaseMessage]: ...


class DefaultHistoryPolicy:
    def for_storage(self, messages: list[BaseMessage]) -> list[BaseMessage]:
        """Exclude transient reasoning blocks without changing the live graph's messages."""
        cleaned: list[BaseMessage] = []
        for msg in messages:
            content = msg.content
            if isinstance(content, list):
                kept = [
                    block
                    for block in content
                    if not (isinstance(block, dict) and block.get("type") == "reasoning")
                ]
                if len(kept) != len(content):
                    msg = msg.model_copy(update={"content": kept})
            cleaned.append(msg)
        return cleaned

    def for_replay(self, messages: list[BaseMessage]) -> list[BaseMessage]:
        return messages


class ResponsesHistoryPolicy(DefaultHistoryPolicy):
    def for_replay(self, messages: list[BaseMessage]) -> list[BaseMessage]:
        """Prepare saved messages for a new turn without modifying the journal."""
        return [_without_response_item_ids(message) for message in messages]


def _without_response_item_ids(message: BaseMessage) -> BaseMessage:
    """Replay full Responses items without references to discarded reasoning.

    Keep the LangGraph message ID and the call_id linking a tool to its result.
    Only the provider's item IDs belong to the original response.
    """
    if (
        not isinstance(message, AIMessage)
        or message.response_metadata.get("object") != "response"
        or not isinstance(message.content, list)
    ):
        return message
    content = message.content.copy()
    for index, block in enumerate(content):
        if not isinstance(block, dict):
            continue
        item_id = block.get("id")
        if not isinstance(item_id, str):
            continue
        if (block.get("type") in ("text", "output_text") and item_id.startswith("msg_")) or (
            block.get("type") == "function_call"
            and item_id.startswith("fc_")
            and block.get("call_id")
        ):
            content[index] = {key: value for key, value in block.items() if key != "id"}
    return message.model_copy(update={"content": content})
