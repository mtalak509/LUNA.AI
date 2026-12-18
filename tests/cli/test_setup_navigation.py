import asyncio
from types import SimpleNamespace

import pytest
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from cli.setup.navigation import MenuStack, choose


class Terminal(DummyOutput):
    def __init__(self) -> None:
        self.text = ""

    def write(self, data: str) -> None:
        self.text += data


async def press(
    keys: str, items: list[tuple[str, str]], selected: str | None = None
) -> tuple[str | None, str]:
    output = Terminal()
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=output):
        pipe.send_text(keys)
        result = await asyncio.wait_for(choose("Setup", items, selected), timeout=2)
        return result, output.text


async def test_back_after_list_change() -> None:
    stack = MenuStack()
    previous_path = ("providers", "compatible")
    draft = SimpleNamespace(model_id="")
    typed_id = "org/custom:8b"
    stack.push(*previous_path)
    original = [("api", "API"), ("configure-providers", "Configure providers"), ("back", "Back")]
    entered, _ = await press("\t\r", original)
    assert entered == "configure-providers"
    for changes in [[("new", "New"), *original], original[1:]]:
        stack.push("defaults", entered)
        stack.push("models", typed_id)
        assert (await press("\x1b", changes))[0] is None
        model_screen, draft.model_id = stack.pop()
        assert model_screen == "models"
        assert (await press("\r", [(typed_id, typed_id)], draft.model_id))[0] == typed_id
        screen, selected = stack.pop()
        assert screen == "defaults"
        activated, display = await press("\r", changes, selected)
        focused = next(key for key, name in changes if f"❯ {name}" in display)
        assert selected == "configure-providers" and activated == focused == selected
    path_after_back = stack.pop()
    assert path_after_back == previous_path and draft.model_id == typed_id


@pytest.mark.parametrize(
    ("keys", "selected", "expected"),
    [
        ("\x1b[A\r", None, "exit"),
        ("\x1b[B\r", "exit", "start"),
        ("\t\r", None, "exit"),
        ("\x1b[Z\r", None, "exit"),
        ("\r", "removed", "start"),
        ("\x1b", None, None),
    ],
)
async def test_root_keys(keys: str, selected: str | None, expected: str | None) -> None:
    result, display = await press(keys, [("start", "Get started"), ("exit", "Exit")], selected)
    assert result == expected
    assert "Back" not in display


async def test_empty_search_and_explicit_back() -> None:
    assert (await press("\r", []))[0] is None
    assert (await press("\r", [("back", "Back")], "removed"))[0] == "back"
