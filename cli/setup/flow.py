"""First launch and interactive configuration. Commit only at explicit save points."""

from typing import cast

from cli import prompt
from cli.banner import startup_banner
from cli.render import console
from cli.setup.connection import PROVIDER_LABELS, edit_connection
from cli.setup.models import pick_model
from cli.setup.navigation import choose
from cli.setup.probe import TestChoice, offer_test
from core import config
from core.config import (
    InfraConfig,
    ProviderId,
    SetupDraft,
    get_config,
    require_default,
    save_settings,
)
from core.providers.registry import connect

BACK = ("back", "Back")


def _save(draft: SetupDraft) -> bool:
    try:
        save_settings(config.LUNA_HOME, draft)
    except ValueError:
        print("Could not save settings. Reopen setup and check the connection and model.")
        return False
    except OSError:
        print("Could not save settings. Check file permissions and reopen setup.")
        return False
    return True


async def _select_default(draft: SetupDraft, *, first: bool = False) -> bool:
    item = draft.connection()
    provider = connect(item)
    old = draft.default_model
    selected = old.model_id if old and old == item.bind(old.model_id) else None
    while selected := await pick_model(provider, selected_id=selected):
        choice: TestChoice | None = None
        while True:
            choice = await offer_test(provider, selected, selected_id=choice)
            if choice is None:
                break
            summary = f"{PROVIDER_LABELS[item.provider]} · {selected} for new sessions\n"
            summary += f"{item.base_url} · {item.api_type}"
            action = await choose(summary, [("save", "Save and start" if first else "Save"), BACK])
            if action == "save":
                draft.select_default(selected)
                return _save(draft)
    return False


async def _onboard(cfg: InfraConfig) -> bool:
    console.print(startup_banner(welcome=True))
    drafts: dict[str, SetupDraft] = {}
    selected = None
    options = [*PROVIDER_LABELS.items(), BACK]
    while await choose("", [("start", "Get started"), ("exit", "Exit")]) == "start":
        while True:
            name = await choose("Choose a provider", options, selected)
            if name in (None, "back"):
                break
            selected = name
            draft = drafts.setdefault(name, SetupDraft(cfg))
            field = None
            while await edit_connection(draft, name, selected_id=field):
                field = "continue"
                if await _select_default(draft, first=True):
                    return True
    return False


async def _test(draft: SetupDraft) -> None:
    provider = connect(draft.connection())
    old = draft.default_model
    if old and old == provider.settings.bind(old.model_id):
        await offer_test(provider, old.model_id)
        return
    selected = None
    while selected := await pick_model(provider, selected_id=selected):
        if await offer_test(provider, selected):
            return


async def _remove(cfg: InfraConfig, name: ProviderId) -> bool:
    action = await choose(
        f"Remove {PROVIDER_LABELS[name]} connection?", [("cancel", "Cancel"), ("remove", "Remove")]
    )
    if action != "remove":
        return False
    draft = SetupDraft(cfg)
    draft.remove(name)
    return _save(draft)


async def _manage(cfg: InfraConfig, name: ProviderId) -> None:
    draft = SetupDraft(cfg)
    label = PROVIDER_LABELS[name]
    default = cfg.default_model and cfg.default_model.provider == name
    removable = name in cfg.providers and not default
    if removable:
        try:
            connect(cfg.providers[name])
        except ValueError:
            while True:
                action = await choose(
                    f"{label} needs credentials",
                    [("edit", "Repair connection"), ("remove", "Remove connection"), BACK],
                )
                if action == "edit":
                    break
                if action != "remove" or await _remove(cfg, name):
                    return

    selected = None
    field = None
    while await edit_connection(draft, name, selected_id=field):
        field = "continue"
        item = draft.connection()
        title = f"{label} · {item.base_url} · {item.api_type}"
        if default:
            title += "\nChoose another default before removing this connection."
        reselect = draft.requires_reselection
        options = [
            ("test", "Test connection"),
            ("save", "Select model and save" if reselect else "Save"),
            ("default", "Choose default model"),
            BACK,
            ("cancel", "Cancel"),
        ]
        if removable:
            options.append(("remove", "Remove connection"))
        while True:
            selected = await choose(title, options, selected)
            if selected in (None, "back"):
                break
            if selected == "test":
                await _test(draft)
            elif selected == "default" or (selected == "save" and reselect):
                if await _select_default(draft):
                    return
            elif selected == "remove":
                if await _remove(cfg, name):
                    return
            else:
                if selected == "save":
                    _save(draft)
                return


async def _providers(*, defaults: bool = False) -> None:
    selected = None
    while True:
        cfg = get_config()
        options: list[tuple[str, str]] = []
        for name, label in PROVIDER_LABELS.items():
            if defaults:
                if name not in cfg.providers:
                    continue
                suffix = (
                    " · Default" if cfg.default_model and cfg.default_model.provider == name else ""
                )
            else:
                suffix = " · Configured" if name in cfg.providers else " · Not configured"
            options.append((name, label + suffix))
        if defaults:
            options.append(("configure", "Configure providers"))
        selected = await choose(
            "Default model" if defaults else "Providers", [*options, BACK], selected
        )
        if selected in (None, "back"):
            return
        if selected == "configure":
            await _providers()
            continue
        provider = cast(ProviderId, selected)
        if defaults:
            draft = SetupDraft(cfg)
            draft.edit(provider)
            try:
                connect(draft.connection())
            except ValueError:
                print("Repair this connection under Providers.")
                continue
            if await _select_default(draft):
                print("Default updated for new sessions.")
                return
        else:
            await _manage(cfg, provider)


async def _settings() -> bool:
    selected = None
    while True:
        cfg = get_config()
        model = cfg.default_model
        label = f"{PROVIDER_LABELS[model.provider]} · {model.model_id}" if model else "Not set"
        title = "Changes apply to new sessions only."
        try:
            require_default(cfg)
        except ValueError:
            title = "Configure a default model or repair credentials under Providers."
        selected = await choose(
            title,
            [
                ("providers", f"Providers · {len(cfg.providers)} configured"),
                ("default", f"Default model · {label}"),
                ("exit", "Exit"),
            ],
            selected,
        )
        if selected in (None, "exit"):
            return True
        await _providers(defaults=selected == "default")


async def run_setup(*, onboarding: bool) -> bool:
    """Return whether startup may continue. Never read setup input from a pipe."""
    if not prompt.is_interactive():
        raise ValueError("Run luna setup in an interactive terminal")
    try:
        return await _onboard(get_config()) if onboarding else await _settings()
    except (KeyboardInterrupt, EOFError):
        return False
