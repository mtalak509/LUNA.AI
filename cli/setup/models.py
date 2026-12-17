"""Search verified models or explicitly enter an unverified ID."""

from cli.setup.connection import PROVIDER_LABELS, read_field
from cli.setup.navigation import choose
from core.providers.base import BaseProvider, ModelInfo
from core.providers.registry import connect


async def pick_model(provider: BaseProvider, *, selected_id: str | None = None) -> str | None:
    connect(provider.settings)
    name = provider.settings.provider
    selected = f"model:{selected_id}" if selected_id else None
    query = ""
    manual_id = ""
    entries: list[ModelInfo] = []
    refresh: bool | None = False
    error = ""
    while True:
        if refresh is not None:
            try:
                entries = await provider.list_models(refresh=refresh)
                error = ""
            except RuntimeError:
                entries = []
                error = "Cannot load models. Check the connection or retry."
            refresh = None
        lines = [f"Models · {PROVIDER_LABELS[name]}"]
        if provider.warning:
            lines.append(provider.warning)
        choices = []
        for entry in entries:
            if query.casefold() in entry.id.casefold() and entry.id.isprintable():
                label = entry.id
                if entry.label != entry.id and entry.label.isprintable():
                    label += f" · {entry.label}"
                choices.append((f"model:{entry.id}", label))
        if not choices:
            lines.append(
                error
                or ("No matching models." if query else "No models with confirmed tool support.")
            )
        choices.append(("search", f"Search models · {query}" if query else "Search models"))
        choices.append(("refresh", "Retry" if error else "Refresh models"))
        if name in ("openrouter", "ollama", "openai_compatible"):
            choices.append(("manual", "Enter model ID manually"))
            if (
                selected_id
                and selected == f"model:{selected_id}"
                and not any(entry.id == selected_id for entry in entries)
            ):
                selected = "manual"
                manual_id = selected_id
        choices.append(("back", "Back"))
        selected = await choose("\n".join(lines), choices, selected)
        if selected is None or selected == "back":
            return None
        if selected == "search":
            text = await read_field("Filter by model ID · leave empty to clear", default=query)
            if text is not None:
                query = text.strip()
                selected = None
        elif selected == "refresh":
            refresh = True
        elif selected == "manual":
            value = await read_field(
                "Tool support is unverified. Consider testing the connection.\nFull model ID",
                default=manual_id,
            )
            if value and value.strip() and value.isprintable():
                return value.strip()
        elif selected.startswith("model:"):
            return selected.removeprefix("model:")
