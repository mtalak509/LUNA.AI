"""CLI slash-command handlers.

`handle_command` mutates the shared `state` (modes, current session) and returns whether
the loop should continue.
"""

from __future__ import annotations

from pathlib import Path

from cli.config import DISPLAY_MODES, save_display, state
from cli.session import projects, set_modes
from core.agent.shell.models import ShellError
from core.agent.tools.fs_paths import FileAccessError
from core.agent.workspace import WorkspaceError

# Name → (arguments, description). One list for /help and prompt completion.
COMMANDS: dict[str, tuple[str, str]] = {
    "/plan": ("", "plan only, write tools hidden"),
    "/act": ("", "carry out the task (write tools available)"),
    "/confirm": ("", "ask before each write tool or shell call"),
    "/accept": ("", "execute tools without confirmation"),
    "/init": ("", "create LUNA.md for this project"),
    "/attach": ("<path> [--overwrite]", "copy a file from disk into attachments/"),
    "/fs": ("[path]", "workspace file tree"),
    "/shell": ("tasks | stop <task_id>", "list or stop shell tasks, including in Plan"),
    "/sessions": ("[--all] [uuid]", "open a saved conversation"),
    "/rebind": ("[directory]", "confirm a new project directory"),
    "/reset": ("", "start a fresh conversation and keep saved history"),
    "/display": ("[compact|full]", "choose tool output detail"),
    "/setup": ("", "configure providers and the default model"),
    "/help": ("", "this help"),
    "/quit": ("", "quit"),
}


def _attach(arg: str) -> None:
    """`/attach <path> [--overwrite]` — copy a host file into the session.

    WorkspaceManager enforces the path policy and size limit.
    """
    source = arg.strip()
    overwrite = source.startswith("--overwrite ") or source.endswith(" --overwrite")
    if overwrite:
        source = source.removeprefix("--overwrite ").removesuffix(" --overwrite").strip()
    source = source.strip("\"'")
    if not source:
        print("usage: /attach <path> [--overwrite]")
        return
    try:
        saved = projects().attach(Path(source), overwrite=overwrite)
    except (WorkspaceError, FileAccessError, OSError) as e:
        print(f"error: {e}")
        return
    print(f"attached: luna://attachments/{saved.path} ({saved.size} bytes)")


async def _display(arg: str) -> None:
    from cli.prompt import ask_choice, is_interactive
    from cli.setup.navigation import choose

    if not arg:
        current = state["display"]
        descriptions = {
            "compact": "Key arguments and errors",
            "full": "Arguments, previews and diffs",
        }
        options = [
            (
                mode,
                f"{mode.title()}  {descriptions[mode]}"
                + ("  ● Current" if mode == current else ""),
            )
            for mode in DISPLAY_MODES
        ]
        if is_interactive():
            selected = await choose("Display mode", options, current)
        else:
            selected = await ask_choice("Display mode", [*options, (None, "Cancel")])
        if selected is None:
            return
        arg = selected
    if arg not in DISPLAY_MODES:
        print("usage: /display [compact|full]")
        return
    state["display"] = arg
    try:
        save_display(arg)
    except OSError:
        print(f"Display mode set to {arg} for this run. Could not save setting.toml.")
    else:
        print(f"✓ Display mode set to {arg}")


async def _sessions(arg: str) -> None:
    from cli.prompt import ask_choice

    current = projects()
    args = arg.split()
    all_projects = "--all" in args
    ids = [part for part in args if part != "--all"]
    if len(ids) > 1 or any(part.startswith("-") for part in ids):
        print("usage: /sessions [--all] [uuid]")
        return
    if all_projects:
        rows = current.manager.list_sessions()
    else:
        rows = current.manager.list_sessions(project=current.workspace)
    if not rows:
        print("(no saved conversations)")
        return
    options = [
        (
            row["session_id"],
            f"{row['last_activity']}  {row['session_id']}  {row['workspace_path']}"
            + (" (unavailable)" if not row["available"] else "")
            + (" (busy)" if row["is_busy"] else ""),
        )
        for row in rows
    ]
    if ids:
        session_id = ids[0]
        if session_id not in {key for key, _ in options}:
            print("No matching session. Use /sessions --all to search all projects.")
            return
    else:
        session_id = await ask_choice("Open a conversation", [(None, "Cancel"), *options])
    if session_id is not None:
        current.select(session_id)
        current.print_history()
        if not current.view_only and not current.workspace.is_dir():
            await ensure_workspace()


async def _rebind(arg: str) -> bool:
    from cli.prompt import ask_choice, ask_text

    current = projects()
    entry = current.entry
    if entry is None or entry.project is None:
        print("Select a saved project conversation to rebind.")
        return False
    print(f"Saved project: {entry.workspace}")
    target = arg or await ask_text("New project directory (empty to cancel)")
    if not target:
        return False
    path = current.manager.catalog.validate_project(Path(target))
    confirmed = await ask_choice(
        f"Rebind {entry.session_id} from {entry.workspace} to {path}?",
        [(False, "Cancel"), (True, "Rebind")],
    )
    if confirmed:
        await current.manager.rebind(entry.session_id, path)
        print(f"Project: {path}")
    return bool(confirmed)


async def ensure_workspace() -> bool:
    current = projects()
    if current.view_only:
        raise ValueError("Legacy conversation is view-only. Use /reset to start a new session.")
    if current.workspace.is_dir():
        return True
    if current.selected is None:
        print(f"Project directory unavailable: {current.workspace}")
        return False
    return await _rebind("")


async def _shell(arg: str) -> None:
    tokens = arg.split()
    if tokens != ["tasks"] and not (len(tokens) == 2 and tokens[0] == "stop"):
        print("usage: /shell tasks | /shell stop <task_id>")
        return
    current = projects()
    session = current.manager.get_session(current.selected) if current.selected else None
    manager = session.shell_manager if session is not None else None
    if manager is None:
        print("error: shell manager unavailable")
        return
    if tokens == ["tasks"]:
        tasks = manager.list_tasks()
        if not tasks:
            print("(no shell tasks)")
        for task in tasks:
            command = " ".join(task.command.split())
            print(f"{task.task_id}  {task.status}  {task.creator}  {command[:160]}")
    else:
        try:
            task = await manager.stop(tokens[1])
        except ShellError as exc:
            print(f"error: {exc}")
            return
        print(f"{task.task_id}  {task.status}")


async def handle_command(line: str) -> bool:
    """Handle a slash command. True — keep the loop going, False — quit."""
    cmd, *rest = line.split(maxsplit=1)
    arg = rest[0].strip() if rest else ""

    if cmd in ("/attach", "/rebind", "/shell") and projects().view_only:
        print("Legacy conversation is view-only. Use /reset to start a new session.")
        return True
    if cmd == "/setup":
        from cli.setup.flow import run_setup

        await run_setup(onboarding=False)
    elif cmd == "/display":
        await _display(arg)
    elif cmd in ("/plan", "/act"):
        set_modes(permission_mode=cmd[1:])
    elif cmd == "/confirm":
        set_modes(decision_mode="confirm")
    elif cmd == "/accept":
        set_modes(decision_mode="accept_all")
    elif cmd == "/attach":
        _attach(arg)
    elif cmd == "/shell":
        await _shell(arg)
    elif cmd == "/fs":
        from cli.prompt import workspace_files

        scope = projects().scope()
        for item in workspace_files(scope, directory=arg or "."):
            print(item)
    elif cmd == "/sessions":
        await _sessions(arg)
    elif cmd == "/rebind":
        await _rebind(arg)
    elif cmd == "/reset":
        projects().new_session()
        print("New conversation")
    elif cmd in ("/help", "/?"):
        width = max(len(f"{name} {args}".strip()) for name, (args, _) in COMMANDS.items())
        print("commands:")
        for name, (args, desc) in COMMANDS.items():
            print(f"  {f'{name} {args}'.strip():<{width}}  {desc}")
        print(
            "keys: esc or ctrl+c — interrupt the turn; shift+tab — plan/act; "
            "alt+enter — new line; @ — a workspace file; ctrl+d — quit"
        )
    elif cmd == "/quit":
        return False
    else:
        print(f"unknown command {cmd!r}; /help")

    return True
