"""Interactive edits to a pending connection."""

import os
from typing import cast, get_args

from prompt_toolkit import PromptSession
from prompt_toolkit.application import get_app_session
from prompt_toolkit.history import DummyHistory
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from pydantic import ValidationError

from cli.setup.navigation import choose
from core.config import ProviderId, ProviderSettings, SetupDraft, normalize_url

PROVIDER_LABELS: dict[ProviderId, str] = {
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "openrouter": "OpenRouter",
    "ollama": "Ollama",
    "openai_compatible": "OpenAI Compatible",
}


async def read_field(label: str, *, secret: bool = False, default: str = "") -> str | None:
    keys = KeyBindings()

    @keys.add("escape")
    def cancel(event: KeyPressEvent) -> None:
        event.app.exit()

    @keys.add("c-c")
    @keys.add("c-d")
    def interrupt(event: KeyPressEvent) -> None:
        event.app.exit(exception=EOFError)

    session: PromptSession[str] = PromptSession(
        # Explicit output bypasses prompt_toolkit's dumb prompt, which echoes passwords.
        output=get_app_session().output if secret else None,
        is_password=secret,
        history=DummyHistory(),
        key_bindings=keys,
        erase_when_done=True,
    )
    return await session.prompt_async(
        f"{label}  (Enter to apply, Esc to cancel)\n❯ ", default=default
    )


async def _url() -> str | None:
    label = "Server URL including any API version prefix"
    while (value := await read_field(label)) is not None:
        try:
            return normalize_url(value.strip())
        except ValueError:
            label = "Enter an HTTP(S) URL without credentials, query or fragment"
    return None


async def _key(draft: SetupDraft, item: ProviderSettings) -> None:
    name = f"{item.provider.upper()}_API_KEY"
    options = [("enter", "Enter a new API key")]
    if os.environ.get(name):
        options.append(("environment", f"Use {name} for {item.base_url}"))
    if item.provider in ("ollama", "openai_compatible"):
        options.append(("anonymous", "Continue without a key"))
    action = await choose(f"API key for {item.base_url}", [*options, ("back", "Back")])
    if action == "enter":
        value = await read_field("API key", secret=True)
        if value is not None:
            draft.set_key(value)
    elif action == "environment":
        draft.use_environment()
    elif action == "anonymous":
        draft.use_anonymous()


def _key_label(draft: SetupDraft, item: ProviderSettings) -> str:
    name = f"{item.provider.upper()}_API_KEY"
    if draft.credential_state == "detached":
        return "Detached · choose credentials"
    if item.credential_source == "anonymous":
        return "No key"
    if not item.api_key:
        return "Required"
    if item.allow_environment and os.environ.get(name):
        return f"Environment · {name}"
    return "••••••••"


async def edit_connection(
    draft: SetupDraft, provider: str, *, selected_id: str | None = None
) -> bool:
    if provider not in get_args(ProviderId):
        raise ValueError("Unknown provider")
    name = cast(ProviderId, provider)
    url_var = f"{provider.upper()}_BASE_URL"
    compatible = name == "openai_compatible"
    override = os.environ.get(url_var)
    if override is not None:
        try:
            normalize_url(override)
        except ValueError:
            await choose(f"Invalid server address. Correct or unset {url_var}.", [("back", "Back")])
            return False
    try:
        draft.edit(name)
    except ValidationError as exc:
        if not compatible or not any(
            e["loc"] == ("base_url",) and e["type"] == "missing" for e in exc.errors()
        ):
            raise
        root = override or await _url()
        if root is None:
            return False
        draft.edit(name, base_url=root)

    selected = selected_id
    error = ""
    while True:
        item = draft.edit(name)
        lines = [f"Configure {PROVIDER_LABELS[name]} · {item.base_url}"]
        options = []
        if compatible:
            lines.append("Streaming and tools may need server-specific patches or adapters.")
            protocol = "Responses API" if item.api_type == "responses" else "Chat Completions"
            options.append(("api", f"API type · {protocol}"))
        if url_var in os.environ:
            lines.append(f"Address provided by {url_var}")
        elif name in ("ollama", "openai_compatible"):
            options.append(("url", f"Base URL · {item.base_url}"))
        options.extend(
            [
                ("key", f"API key · {_key_label(draft, item)}"),
                ("continue", "Continue"),
                ("back", "Back"),
            ]
        )
        if error:
            lines.append(error)
        selected = await choose("\n".join(lines), options, selected)
        error = ""
        if selected in (None, "back"):
            return False
        if selected == "api":
            api = await choose(
                "API type",
                [
                    ("chat_completions", "Chat Completions"),
                    ("responses", "Responses API"),
                    ("back", "Back"),
                ],
                item.api_type,
            )
            if api in ("chat_completions", "responses"):
                draft.edit(name, api_type="responses" if api == "responses" else "chat_completions")
        elif selected == "url":
            if url := await _url():
                draft.edit(name, base_url=url)
        elif selected == "key":
            try:
                await _key(draft, item)
            except ValueError:
                error = "Invalid credentials. Choose an API key option again."
        elif selected == "continue":
            try:
                draft.connection()
                return True
            except ValueError:
                error = "Choose credentials for this endpoint."
                selected = "key"
