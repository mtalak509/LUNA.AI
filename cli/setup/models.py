"""Search verified models or explicitly enter an unverified ID."""

from cli.setup.connection import PROVIDER_LABELS, read_field
from cli.setup.navigation import choose
from core.providers.base import BaseProvider, ModelInfo
from core.providers.registry import connect


async def _manual(default: str) -> str | None:
    value = await read_field(
        "Tool support is unverified. Consider testing the connection.\nFull model ID",
        default=default,
    )
    return value.strip() if value and value.strip() and value.isprintable() else None


async def _openrouter(provider: BaseProvider, selected_id: str | None) -> str | None:
    manual = ("manual", "Enter model ID manually")
    actions = [manual, ("browse", "Browse available models")]
    selected: str | None = "manual"
    while selected := await choose("Choose a model", actions, selected):
        if selected == "manual":
            if value := await _manual(selected_id or ""):
                return value
            continue
        refresh = False
        while True:
            try:
                entries = await provider.list_models(refresh=refresh)
                items = [
                    (item.id, item.id) for item in entries if item.id.isprintable() and item.id
                ]
                error = "No models with confirmed tool support."
            except RuntimeError:
                items = []
                error = "Cannot load models. Check the connection or retry."
            if items:
                title = "Choose a model"
                if provider.warning:
                    title += "\n" + provider.warning
                model = await choose(title, items, selected_id, searchable=True)
                if model is not None:
                    return model
                break
            action = await choose(error, [("retry", "Retry"), manual])
            if action == "manual":
                if value := await _manual(selected_id or ""):
                    return value
            if action != "retry":
                break
            refresh = True
    return None


async def pick_model(provider: BaseProvider, *, selected_id: str | None = None) -> str | None:
    connect(provider.settings)
    name = provider.settings.provider
    if name == "openrouter":
        return await _openrouter(provider, selected_id)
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
        if name in ("ollama", "openai_compatible"):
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
            if value := await _manual(manual_id):
                return value
        elif selected.startswith("model:"):
            return selected.removeprefix("model:")
