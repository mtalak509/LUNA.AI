"""Keyboard selection and return points for setup screens."""

from prompt_toolkit.application import Application
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from prompt_toolkit.layout import Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl


class MenuStack:
    """Remember the path and highlighted item independently of changing lists."""

    def __init__(self) -> None:
        self._path: list[tuple[str, str]] = []

    def push(self, screen: str, selected_id: str) -> None:
        self._path.append((screen, selected_id))

    def pop(self) -> tuple[str, str]:
        return self._path.pop()


async def choose(
    title: str, items: list[tuple[str, str]], selected_id: str | None = None
) -> str | None:
    """Return an item ID or None on cancellation. Callers supply nested Back rows."""
    if not items:
        return None
    index = next((i for i, (key, _) in enumerate(items) if key == selected_id), 0)
    bindings = KeyBindings()

    @bindings.add("up")
    @bindings.add("s-tab")
    def previous(event: KeyPressEvent) -> None:
        nonlocal index
        index = (index - 1) % len(items)

    @bindings.add("down")
    @bindings.add("tab")
    def following(event: KeyPressEvent) -> None:
        nonlocal index
        index = (index + 1) % len(items)

    @bindings.add("enter")
    def activate(event: KeyPressEvent) -> None:
        event.app.exit(result=items[index][0])

    @bindings.add("c-c")
    @bindings.add("c-d")
    def interrupt(event: KeyPressEvent) -> None:
        event.app.exit(exception=EOFError)

    @bindings.add("escape")
    def cancel(event: KeyPressEvent) -> None:
        event.app.exit()

    def render() -> StyleAndTextTuples:
        lines: StyleAndTextTuples = [("bold", title)]
        for i, (_, label) in enumerate(items):
            lines.append(("", "\n"))
            if i == index:
                lines.extend([("[SetCursorPosition]", ""), ("bold ansicyan", f"❯ {label}")])
            else:
                lines.append(("", f"  {label}"))
        return lines

    control = FormattedTextControl(render, focusable=True, show_cursor=False)
    app: Application[str | None] = Application(
        layout=Layout(Window(control, wrap_lines=True, dont_extend_height=True)),
        key_bindings=bindings,
        erase_when_done=True,
    )
    return await app.run_async()
