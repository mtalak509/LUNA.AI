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


async def test_filter_empty_then_select():
    items = [(str(i), f"org/model-{i}") for i in range(100)]
    output = Terminal()
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=output):
        pipe.send_text("Z\r\x7fMODEL-9\x1b[B\r")
        result = await asyncio.wait_for(choose("Models", items, searchable=True), timeout=2)
    assert result == "90"
    assert "Search" in output.text
    assert "model-99" not in output.text


async def test_long_menu_wraps():
    result, text = await press("\x1b[A\r", [(str(i), f"row-{i}") for i in range(50)])
    assert result == "49"
    assert "row-20" not in text
    assert "Enter" in text


async def test_resize_keeps_selected_model_and_search(monkeypatch):
    from prompt_toolkit.application import Application
    from prompt_toolkit.data_structures import Size

    output = Terminal()
    size = Size(rows=16, columns=60)
    monkeypatch.setattr(output, "get_size", lambda: size)
    run = Application.run_async
    frames = asyncio.Queue()

    async def observe(app):
        app.after_render += lambda sender: frames.put_nowait(sender)
        return await run(app)

    monkeypatch.setattr(Application, "run_async", observe)
    items = [(str(i), f"model-{i}") for i in range(80)]
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=output):
        task = asyncio.create_task(choose("Models", items, "78", searchable=True))
        app = await asyncio.wait_for(frames.get(), 2)
        assert "❯ model-78" in output.text
        size = Size(rows=6, columns=30)
        output.text = ""
        app._on_resize()
        await asyncio.wait_for(frames.get(), 2)
        assert "❯ model-78" in output.text
        assert "Search" in output.text and "Esc" in output.text
        pipe.send_text("\r")
        assert await asyncio.wait_for(task, 2) == "78"


@pytest.mark.parametrize("rows,searchable", [(4, True), (3, True), (2, False), (1, False)])
async def test_tiny_menu_never_accepts_hidden_choice(rows, searchable, monkeypatch):
    from prompt_toolkit.data_structures import Size

    output = Terminal()
    monkeypatch.setattr(output, "get_size", lambda: Size(rows=rows, columns=50))
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=output):
        pipe.send_text("\r\x03" if rows == 1 else "\r")
        action = choose("Run it?", [("yes", "Yes"), ("no", "No")], searchable=searchable)
        if rows == 1:
            with pytest.raises(EOFError):
                await asyncio.wait_for(action, timeout=2)
        else:
            assert await asyncio.wait_for(action, timeout=2) == "yes"
            assert "❯ Yes" in output.text
            if searchable:
                assert "Search" in output.text


async def test_truncated_approval_cannot_enable_always(monkeypatch):
    from prompt_toolkit.data_structures import Size

    from cli import prompt

    output = Terminal()
    monkeypatch.setattr(output, "get_size", lambda: Size(rows=2, columns=5))
    monkeypatch.setattr(prompt, "is_interactive", lambda: True)
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=output):
        pipe.send_text("\x1b[B\r\x03")
        options = [(True, "Yes"), ("always", "Yes, and don't ask again"), (False, "No")]
        with pytest.raises(EOFError):
            await asyncio.wait_for(prompt.ask_choice("Run it?", options), timeout=2)
