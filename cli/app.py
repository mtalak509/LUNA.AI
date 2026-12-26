"""CLI entry point: a REPL loop over the AgentSession runner.

A turn runs as an asyncio.Task plus an event queue, and the stream is printed with rich
(`cli/render.py`). Input is prompt_toolkit (`cli/prompt.py`): history, `/commands` and
`@files` with completion, and a status line. The runner separates the turn from the
consumer, so the CLI can answer HITL and interrupt a turn: on `hitl_*` it reads the
answer and calls `session.resolve_hitl(...)`, on esc/ctrl+c it calls
`session.cancel_turn()`. Use /setup to configure a model.

Run:     python -m cli   (or the `luna` console script)
Commands: /init  /plan /act  /confirm /accept  /attach <path>  /fs [path]
          /reset  /setup  /display [compact|full]  /help  /quit
Keys:    esc/ctrl+c — interrupt the turn; shift+tab — plan/act; alt+enter — new line;
         ctrl+c twice on an empty line, or ctrl+d — quit.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time

from rich.text import Text

from cli import prompt
from cli.banner import startup_banner
from cli.commands import ensure_workspace, handle_command
from cli.config import CLI_ROOT, load_display, state
from cli.prompt import Prompter
from cli.render import console
from cli.session import bootstrap_process, projects
from cli.setup.flow import run_setup
from cli.turn import drive_turn
from core.agent.procedures import INIT_PROMPT_REL
from core.config import get_config, require_default

EXIT_WINDOW = 2.0  # seconds between two ctrl+c on an empty line to quit


async def main(*, setup: bool = False) -> None:
    CLI_ROOT.mkdir(parents=True, exist_ok=True)
    state["display"] = load_display()
    # Provider SDK diagnostics can contain sensitive request data.
    log = logging.FileHandler(CLI_ROOT / "repl.log", encoding="utf-8", delay=True)
    log.addFilter(lambda record: record.name.startswith(("cli.", "core.")))
    logging.basicConfig(level=logging.INFO, handlers=[log])

    onboarding = False
    if setup and not prompt.is_interactive():
        raise SystemExit("Run luna setup in an interactive terminal")
    try:
        if setup:
            await run_setup(onboarding=False)
            return
        if prompt.is_interactive():
            cfg = get_config()
            onboarding = cfg.default_model is None
            if onboarding:
                if not await run_setup(onboarding=True):
                    return
            else:
                console.print(startup_banner())
                try:
                    require_default(cfg)
                except ValueError:
                    await run_setup(onboarding=False)
        else:
            console.print(startup_banner())
    except (ValueError, OSError):
        raise SystemExit(
            "Check config.toml, .env permissions and environment settings, then run luna setup."
        ) from None

    current = bootstrap_process()
    state["projects"] = current
    try:
        if onboarding:
            current.runner()
        console.print(
            Text.assemble(
                f"Project: {current.workspace}. ",
                ("/help — commands, /quit — quit.", "dim"),
            )
        )
        await _run_repl()
    finally:
        try:
            await current.manager.close()
        finally:
            state["projects"] = None


async def _run_repl() -> None:
    prompter = Prompter()
    interactive = prompt.is_interactive()
    last_interrupt = 0.0
    while True:
        try:
            if interactive:
                console.print()
            line = (await prompter.read()).strip()
        except KeyboardInterrupt:
            now = time.monotonic()
            if now - last_interrupt < EXIT_WINDOW:
                break
            last_interrupt = now
            console.print(Text("ctrl+c again — quit", style="dim"))
            continue
        except (EOFError, asyncio.CancelledError):
            break

        if not line:
            continue

        try:
            if line.startswith("/") and line != "/init":
                if line.split(maxsplit=1)[0] == "/init":
                    console.print("usage: /init")
                elif not await handle_command(line):
                    break
                continue
            if not await ensure_workspace():
                continue
            current = projects()
            if line == "/init":
                try:
                    line = current.init_memory_prompt()
                except (OSError, ValueError) as exc:
                    console.print(Text(f"Cannot load {INIT_PROMPT_REL}: {exc}", style="bold red"))
                    continue
            await drive_turn(current.runner(), line)
            if not interactive:
                console.print()
        except (EOFError, KeyboardInterrupt):
            continue
        except ValueError as exc:
            if not prompt.is_interactive():
                raise SystemExit(str(exc)) from None
            console.print(Text(str(exc), style="bold red"))
        except Exception as e:
            console.print(Text(f"\n[error] {type(e).__name__}: {e}", style="bold red"))


def run() -> None:
    """Synchronous wrapper for the entry point (`python -m cli` / the `luna` script)."""
    try:
        args = sys.argv[1:]
        if args and args != ["setup"]:
            raise SystemExit("Usage: luna [setup]")
        asyncio.run(main(setup=bool(args)))
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    run()
