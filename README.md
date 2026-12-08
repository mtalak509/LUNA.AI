```
██╗     ██╗   ██╗███╗   ██╗ █████╗
██║     ██║   ██║████╗  ██║██╔══██╗
██║     ██║   ██║██╔██╗ ██║███████║
██║     ██║   ██║██║╚██╗██║██╔══██║
███████╗╚██████╔╝██║ ╚████║██║  ██║
╚══════╝ ╚═════╝ ╚═╝  ╚═══╝╚═╝  ╚═╝

█████╗  ██████╗ ███████╗███╗   ██╗████████╗
██╔══██╗██╔════╝ ██╔════╝████╗  ██║╚══██╔══╝
███████║██║  ███╗█████╗  ██╔██╗ ██║   ██║
██╔══██║██║   ██║██╔══╝  ██║╚██╗██║   ██║
██║  ██║╚██████╔╝███████╗██║ ╚████║   ██║
╚═╝  ╚═╝ ╚═════╝ ╚══════╝╚═╝  ╚═══╝   ╚═╝
```

# LUNA

**A personal work assistant for reading and editing documents and files.**

You talk to LUNA in plain language — "find where the price is set in this report and change it to
42" — and it does the work by calling tools: finding files, searching inside them, reading the
part that matters, applying edits. Under the hood it is a **thin harness around one LLM agent**. There is no workflow
engine and no database: the agent decides each next step by itself, and documents and history
live as plain files on disk. Live shell tasks are owned in memory by their session. You use it
through a **command-line REPL** or a **local HTTP API**, both backed by the same
agent core.

The agent can also run **host shell commands** with Bash on Linux or PowerShell on Windows.
Main and subagents share foreground/background tasks within a session. Shell uses the host
user's filesystem and network access and creates no checkpoints. Plan blocks every shell
action; Confirm asks before each call. Users can list or stop existing tasks with `/shell tasks`
and `/shell stop <task_id>`, including in Plan. Closing the session stops its tasks. See the
[shell reference](openwiki/tools/host-shell.md) for output pagination, limits and HTTP controls.

## How to run

You need **Python 3.11** and a reachable LLM provider. From the repo root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .[dev]
# Supply a credential for this shell or edit ~/.luna/.env after first launch
$env:OPENROUTER_API_KEY = "<your key>"
```

Then pick an interface:

```powershell
# Command-line assistant (talks to the agent directly, no server)
python -m cli            # or just: luna

# Local HTTP API and interactive API docs at http://localhost:8000/docs
luna-web                # or: uvicorn core.app.server:create_app --factory --host 127.0.0.1 --port 8000
```

Start `luna` in the directory you want to work on. The first message or attachment
saves the conversation under `~/.luna/sessions/<uuid>/`. Use `/sessions` to reopen
conversations for this directory and `/sessions --all` to find a moved project.
The local API can open the same conversation between turns. Its browser client is
tracked in [015](planning/ideas/015-luna-web-frontend.md).

When upgrading from 0.2.1 or earlier, stop every old CLI and server before
starting the new writers. If you need an old workspace, copy it first. The
one-time cutover command deletes recognised legacy conversations, including
their workspaces and attachments:

```console
python -m core.agent.cutover --retire-legacy
```

If a process exits during session creation, stop all CLI and server processes and rerun
the same command to remove abandoned staging directories.

With Docker:

```powershell
cd docker && docker compose up --build    # API docs on localhost:8000/docs
```

Compose persists the container user's sessions in the `luna-user-home` volume.
To share host CLI sessions with the container on Linux, bind the same LUNA home
to `/home/appuser/.luna` and mount each project at its original absolute path.
The container user needs access to both locations. Native CLI and native web on
the same machine use the same paths automatically.

## Choosing an LLM provider

The CLI and server read `~/.luna/config.toml` at the start of each turn. For example:

```toml
llm_provider = "openrouter"
rag_enabled = false

[openrouter]
llm_model = "qwen/qwen3-235b-a22b"
```

An optional top-level `enabled_tools` array selects tool names. By default the agent uses
the full pool allowed by its scope and enabled integrations. Provider keys such as
`OPENROUTER_API_KEY` belong in `~/.luna/.env`. On POSIX the credentials file must be
owner-only (mode 0600). On Windows, grant access only to the current user. Process environment variables take precedence, including
`LLM_PROVIDER`, `OPENROUTER_LLM_MODEL`, and provider keys.

Available providers:

- `openrouter` — a public gateway to many models under one key
- `gpustack` — vLLM served through GPUStack (Responses API)
- `ollama` — a local Ollama instance

## Documentation

Full documentation lives in [`openwiki/`](openwiki/quickstart.md) — start with the
[quickstart](openwiki/quickstart.md) for a task map, or the
[architecture overview](openwiki/architecture/overview.md) for the big picture. The wiki is
generated and kept in sync with the code by [OpenWiki](https://github.com/langchain-ai/openwiki).
