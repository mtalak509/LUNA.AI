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
through the local **command-line REPL**, which calls the agent directly.

The agent can also run **host shell commands** with Bash on Linux or PowerShell on Windows.
Main and subagents share foreground/background tasks within a session. Shell uses the host
user's filesystem and network access and creates no checkpoints. Plan blocks every shell
action; Confirm asks before each call. Users can list or stop existing tasks with `/shell tasks`
and `/shell stop <task_id>`, including in Plan. Closing the session stops its tasks. See the
[shell reference](openwiki/tools/host-shell.md) for output pagination and limits.

## Install LUNA

Download the Linux x64 or Windows x64 archive from [GitHub Releases](https://github.com/mtalak509/LUNA.AI/releases).
Extract the entire archive and keep the executable beside its support files.
Run the executable from your project directory. The archive includes Python. You can run it without Node.js.

For versions published to npm, install the launcher with `npm install -g luna-core`
and run `luna` from your project directory. npm selects the matching x64 package.

Follow the setup wizard on first launch. If you used the configuration format
from before 0.4.0, run `luna setup` again. Use `/sessions` to open saved history.
Conversations without a model binding are available for viewing only.

## Build a standalone archive

From the repository root on Linux x64 or Windows x64, with Git, uv and native
Python 3.11 available, build the committed revision in a fresh environment.

```console
uv run --no-project --python 3.11 scripts/build_standalone.py
```

The output directory must be new. Pass `--output dist/another-build` for a repeat run.
The default is `dist/linux-x64` or `dist/win32-x64`. The build verifies the extracted
archive and writes a SHA-256 digest and dependency versions to `report.json`.
Use the archive for distribution. Keep the report, wheel and module inventory for review.

Extract the whole archive and run `/path/to/luna/luna` or `C:\path\to\luna\luna.exe`
from your project. Keep the support files beside the executable. No separate Python
installation is needed at runtime. A model turn requires a configured provider.
Shell commands use Bash or PowerShell on the host. The [release workflow](.github/workflows/release.yml)
checks both x64 builds on native runners. Interactive Windows verification is pending.

## Local npm preview

The command is `luna`. The public npm package named `luna` belongs to another project.
The private preview uses `luna-core` for the launcher and `luna-core-linux-x64` or
`luna-core-windows-x64` for the platform package. Node.js runs the launcher.
Python is only needed to prepare the packages.

After the standalone build, try the following from the repository root on Linux x64.
Use a new output directory on each run (`--output` overrides `dist/npm`).

```bash
python3.11 -m scripts.pack_npm dist/linux-x64
prefix="$(mktemp -d)"
npm install --global --prefix "$prefix" --offline --ignore-scripts --no-audit dist/npm/*.tgz
export PATH="$prefix/bin:$PATH"
luna
```

The packer checks the archive digest against the trusted build report and matches the
bundled version to `pyproject.toml`. Install both local tarballs together. The launcher
requires the matching native package and passes the current directory and terminal
through to LUNA. No registry publication or install scripts are involved.

## Run from source

You need **Python 3.11** and a reachable LLM provider. From the repo root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .[dev]
```

Start the CLI in your project directory.

```powershell
# Command-line assistant (talks to the agent directly, no server)
python -m cli            # or just: luna
```

Start `luna` in the directory you want to work on. Follow the first-run wizard to
connect a model. LUNA saves each conversation under `~/.luna/sessions/<uuid>/`. Use `/sessions` to reopen
conversations for this directory and `/sessions --all` to find a moved project.

When upgrading from 0.2.1 or earlier, stop every old CLI and server before
starting the new writers. If you need an old workspace, copy it first. The
one-time cutover command deletes recognised legacy conversations, including
their workspaces and attachments:

```console
python -m core.agent.cutover --retire-legacy
```

If a process exits during session creation, stop all CLI and server processes and rerun
the same command to remove abandoned staging directories.

## Choosing an LLM provider

Run `luna setup` or type `/setup` in the CLI. Choose OpenAI, Anthropic, OpenRouter,
Ollama or OpenAI Compatible (including GPUStack and vLLM). A new default applies
to new sessions. Use `/reset` to start one.

If you used the previous settings format, run setup again. Older conversations
without a model binding remain available for reading. See the
[provider setup guide](openwiki/integrations/llm-providers-and-config.md) for
connection options, credential storage and compatibility limits.

## Documentation

Full documentation lives in [`openwiki/`](openwiki/quickstart.md) — start with the
[quickstart](openwiki/quickstart.md) for a task map, or the
[architecture overview](openwiki/architecture/overview.md) for the big picture. The wiki is
generated and kept in sync with the code by [OpenWiki](https://github.com/langchain-ai/openwiki).
