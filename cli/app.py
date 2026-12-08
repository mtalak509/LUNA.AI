"""CLI entry point: a REPL loop over the AgentSession runner.

A turn runs as an asyncio.Task plus an event queue, and the stream is printed with rich
(`cli/render.py`). Input is prompt_toolkit (`cli/prompt.py`): history, `/commands` and
`@files` with completion, and a status line. The runner separates the turn from the
consumer, so the CLI can answer HITL and interrupt a turn: on `hitl_*` it reads the
answer and calls `session.resolve_hitl(...)`, on esc/ctrl+c it calls
`session.cancel_turn()`. No HTTP server; a running LLM provider (.env) is required.

Run:     python -m cli   (or the `luna` console script)
Commands: /plan /act  /confirm /accept  /attach <path>  /fs [path]
          /reset  /help  /quit
Keys:    esc/ctrl+c — interrupt the turn; shift+tab — plan/act; alt+enter — new line;
         ctrl+c twice on an empty line, or ctrl+d — quit.
"""

from __future__ import annotations

import asyncio
import logging
import time

from rich.text import Text

from cli.banner import print_banner
from cli.commands import ensure_workspace, handle_command
from cli.config import CLI_ROOT, state
from cli.prompt import Prompter
from cli.render import console
from cli.session import bootstrap_process, projects
from cli.turn import drive_turn

EXIT_WINDOW = 2.0  # seconds between two ctrl+c on an empty line to quit


async def main() -> None:
    # Logs go to a file, not the console: the CLI shows only the render, and traces of
    # real bugs land in repl.log (ordinary tool failures stay quiet debug; see
    # ToolErrorMiddleware). mkdir before basicConfig: the file handler opens the log
    # immediately.
    CLI_ROOT.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, filename=CLI_ROOT / "repl.log", encoding="utf-8")

    console.print(Text(print_banner(), style="yellow"))

    current = bootstrap_process()
    state["projects"] = current
    try:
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
    last_interrupt = 0.0
    while True:
        try:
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
            if line.startswith("/"):
                if not await handle_command(line):
                    break
                continue
            if not await ensure_workspace():
                continue
            await drive_turn(projects().runner(), line)
            console.print()
        except (EOFError, KeyboardInterrupt):
            continue
        except Exception as e:
            console.print(Text(f"\n[error] {type(e).__name__}: {e}", style="bold red"))


def run() -> None:
    """Synchronous wrapper for the entry point (`python -m cli` / the `luna` script)."""
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    run()
