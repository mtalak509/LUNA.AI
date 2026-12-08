"""CLI slash-command handlers.

`handle_command` mutates the shared `state` (modes, current session) and returns whether
the loop should continue.
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from cli.config import SESSION_DIR, state
from cli.session import new_session
from core.agent.shell.models import ShellError
from core.agent.tools.fs_paths import FileAccessError
from core.agent.workspace import WorkspaceError, WorkspaceManager

# Name → (arguments, description). One list for /help and prompt completion.
COMMANDS: dict[str, tuple[str, str]] = {
    "/plan": ("", "plan only, write tools hidden"),
    "/act": ("", "carry out the task (write tools available)"),
    "/confirm": ("", "ask before each write tool or shell call"),
    "/accept": ("", "execute tools without confirmation"),
    "/attach": ("<path> [--overwrite]", "copy a file from disk into attachments/"),
    "/fs": ("[path]", "workspace file tree"),
    "/shell": ("tasks | stop <task_id>", "list or stop shell tasks, including in Plan"),
    "/reset": ("", "start a new empty session"),
    "/help": ("", "this help"),
    "/quit": ("", "quit"),
}


def _workspace() -> WorkspaceManager:
    return WorkspaceManager(
        workspace_path=SESSION_DIR / "workspace",
        session_root=SESSION_DIR,
    )


def _attach(arg: str) -> None:
    """`/attach <path> [--overwrite]` — copy a host file into the session.

    The CLI and HTTP uploads use the same path policy and size limit.
    """
    tokens = arg.split()
    overwrite = "--overwrite" in tokens
    # The path is the rest of the line, not the first token: Windows paths contain spaces.
    source = " ".join(t for t in tokens if t != "--overwrite").strip().strip("\"'")
    if not source:
        print("usage: /attach <path> [--overwrite]")
        return
    try:
        saved = _workspace().attach_from_host(Path(source), overwrite=overwrite)
    except (WorkspaceError, FileAccessError, OSError) as e:
        print(f"error: {e}")
        return
    print(f"attached: luna://attachments/{saved.path} ({saved.size} bytes)")


def _print_tree(root: Path, prefix: str = "") -> None:
    try:
        if not root.exists():
            print("(empty)")
            return
        for child in sorted(root.iterdir(), key=lambda c: (c.is_file(), c.name)):
            if child.name == ".runtime":
                continue
            print(f"{prefix}{child.name}{'/' if child.is_dir() else ''}")
            if child.is_dir():
                _print_tree(child, prefix + "  ")
    except OSError as e:
        print(f"could not list the tree: {e}")


def _wipe_session(session_root: Path) -> None:
    """Delete the session contents (SESSION_DIR) for a fresh start.

    repl.log lives one level up (in the process root SESSION_ROOT), so it is not deleted —
    but the walk skips it anyway, in case an old layout left the log inside the session
    (WinError 32 on an open file).
    """
    if not session_root.exists():
        return
    for child in session_root.iterdir():
        if child.name == "repl.log":
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


async def _shell(arg: str) -> None:
    tokens = arg.split()
    if tokens != ["tasks"] and not (len(tokens) == 2 and tokens[0] == "stop"):
        print("usage: /shell tasks | /shell stop <task_id>")
        return
    session = state["session"]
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
    """Handle a slash command. True — keep the loop going, False — quit.

    The current session is read and replaced in `state["session"]`.
    """
    cmd, *rest = line.split(maxsplit=1)
    arg = rest[0].strip() if rest else ""

    if cmd in ("/plan", "/act"):
        state["perm"] = cmd[1:]
    elif cmd == "/confirm":
        state["dec"] = "confirm"
    elif cmd == "/accept":
        state["dec"] = "accept_all"
    elif cmd == "/attach":
        _attach(arg)
    elif cmd == "/shell":
        await _shell(arg)
    elif cmd == "/fs":
        _print_tree(SESSION_DIR / "workspace" / arg if arg else SESSION_DIR / "workspace")
    elif cmd == "/reset":
        session = state["session"]
        if session is not None:
            await session.close()
        await asyncio.to_thread(_wipe_session, SESSION_DIR)
        state["session"] = new_session()
        print("session reset")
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
