"""History transformations preserve the live graph and the stored response items."""

from langchain_core.messages import AIMessage, HumanMessage

from core.agent.message_history import for_replay, for_storage


def test_storage_and_replay_leave_their_inputs_intact() -> None:
    answer = {"type": "text", "text": "done", "id": "msg_1"}
    live = AIMessage(
        content=[{"type": "reasoning", "id": "rs_1"}, answer],
        response_metadata={"object": "response"},
        tool_calls=[{"name": "read", "args": {}, "id": "call_1"}],
    )
    [saved] = for_storage([live])
    [replayed] = for_replay([saved])

    assert live.content[0]["type"] == "reasoning"
    assert saved.content == [answer]
    assert saved.content[0]["id"] == "msg_1"
    assert replayed.content == [{"type": "text", "text": "done"}]
    assert replayed.tool_calls == saved.tool_calls == live.tool_calls


def test_plain_messages_pass_through_unchanged() -> None:
    messages = [AIMessage(content="just text"), HumanMessage(content="hi")]
    assert for_replay(for_storage(messages)) == messages
