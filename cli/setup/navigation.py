"""Keyboard selection and return points for setup screens."""

from prompt_toolkit.application import Application, get_app
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from prompt_toolkit.layout import Dimension, HSplit, Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.utils import get_cwidth
from prompt_toolkit.widgets import TextArea


class MenuStack:
    """Remember the path and highlighted item independently of changing lists."""

    def __init__(self) -> None:
        self._path: list[tuple[str, str]] = []

    def push(self, screen: str, selected_id: str) -> None:
        self._path.append((screen, selected_id))

    def pop(self) -> tuple[str, str]:
        return self._path.pop()


async def choose(
    title: str,
    items: list[tuple[str, str]],
    selected_id: str | None = None,
    *,
    searchable: bool = False,
    require_full_label: bool = False,
) -> str | None:
    """Return an item ID or None on cancellation. Callers supply nested Back rows."""
    if not items:
        return None
    index = next((i for i, (key, _) in enumerate(items) if key == selected_id), 0)
    options = items
    bindings = KeyBindings()

    def filter_items(buffer: Buffer) -> None:
        nonlocal options, index
        query = buffer.text.strip().casefold()
        options = [item for item in items if query in item[1].casefold()]
        index = 0

    @bindings.add("up")
    @bindings.add("s-tab")
    def previous(event: KeyPressEvent) -> None:
        nonlocal index
        index = (index - 1) % max(1, len(options))

    @bindings.add("down")
    @bindings.add("tab")
    def following(event: KeyPressEvent) -> None:
        nonlocal index
        index = (index + 1) % max(1, len(options))

    def rows() -> int:
        return get_app().output.get_size().rows

    @bindings.add("enter")
    def activate(event: KeyPressEvent) -> None:
        width = event.app.output.get_size().columns
        if not options or rows() < 2 or width < 4:
            return
        if require_full_label and get_cwidth(options[index][1]) + 2 > width:
            return
        event.app.exit(result=options[index][0])

    @bindings.add("c-c")
    @bindings.add("c-d")
    def interrupt(event: KeyPressEvent) -> None:
        event.app.exit(exception=EOFError)

    @bindings.add("escape")
    def cancel(event: KeyPressEvent) -> None:
        event.app.exit()

    def render() -> StyleAndTextTuples:
        if not options:
            return [("ansiyellow", "No matching models.")]
        lines: StyleAndTextTuples = []
        width = get_app().output.get_size().columns
        for i, (_, label) in enumerate(options):
            if i:
                lines.append(("", "\n"))
            if require_full_label and get_cwidth(label) + 2 > width:
                label = "… Resize to choose"
            if i == index:
                lines.extend([("[SetCursorPosition]", ""), ("bold ansicyan", f"❯ {label}")])
            else:
                lines.append(("", f"  {label}"))
        return lines

    def hints() -> str:
        if get_app().output.get_size().columns < 39:
            return "↑ ↓  Enter  Esc"
        cancel_label = "Exit" if any(key == "exit" for key, _ in items) else "Back"
        return f"↑ ↓ Navigate   Enter Select   Esc {cancel_label}"

    def count() -> str:
        return f"{index + 1 if options else 0} / {len(options)} matches"

    windows = []
    if title:
        windows.append(
            Window(
                FormattedTextControl([("bold", title)]),
                wrap_lines=True,
                height=lambda: 0 if rows() <= (3 if searchable else 1) else Dimension(min=1),
                dont_extend_height=True,
            )
        )
    if searchable:
        search = TextArea(prompt="Search: ", multiline=False)
        search.buffer.on_text_changed += filter_items
        windows.append(search.window)
    control = FormattedTextControl(render, focusable=not searchable, show_cursor=False)
    windows.append(
        Window(control, wrap_lines=True, height=Dimension(min=1, max=7), dont_extend_height=True)
    )
    if searchable:
        windows.append(Window(FormattedTextControl(count), height=lambda: int(rows() >= 5)))
    windows.append(
        Window(
            FormattedTextControl(hints), height=lambda: int(rows() >= 3), style="ansibrightblack"
        )
    )
    app: Application[str | None] = Application(
        layout=Layout(HSplit(windows)),
        key_bindings=bindings,
        erase_when_done=True,
    )
    return await app.run_async()
