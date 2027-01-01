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

**LUNA is a command-line assistant for working with files in a project directory.**
Ask it to compare reports, find inconsistencies or edit a document. LUNA uses the
model you choose and saves conversation history on your machine.

## Install and run

On **Linux x64 or Windows x64**, use Node.js and npm to install
[`luna-core`](https://www.npmjs.com/package/luna-core). The command is `luna`.
The npm package named `luna` belongs to a different project.

```sh
npm install -g luna-core
```

Open a terminal in the directory you want LUNA to work in and run:

```sh
luna
```

npm installs the launcher and one matching native package, either
`luna-core-linux-x64` or `luna-core-windows-x64`. Keep optional dependencies
enabled. Both builds include Python.

At startup LUNA checks the npm registry for a newer stable release. It waits up
to one second and skips the hint when offline. Updates are manual.

### Standalone download

If you prefer to run LUNA without Node.js, download the archive for your platform
from [GitHub Releases](https://github.com/mtalak509/LUNA.AI/releases/latest).
Check the download against `SHA256SUMS` and extract the entire archive.
Keep the executable and its support files together. From your project directory,
run the executable using the path where you extracted it.

| Platform | Archive suffix | Example command |
| --- | --- | --- |
| Linux x64 | `-linux-x64.tar.gz` | `~/apps/luna/luna` |
| Windows x64 | `-win32-x64.zip` | `C:\apps\luna\luna.exe` |

## First session

Follow the first-run wizard to connect OpenAI, Anthropic, OpenRouter, Ollama or
an OpenAI-compatible endpoint. You can reopen the wizard with `luna setup`
from your terminal or `/setup` inside LUNA. Use `/reset` to start a new
conversation with the new default model. Existing sessions keep their model.
See the [provider guide](openwiki/integrations/llm-providers-and-config.md)
for credentials and compatibility limits.

For OpenRouter, enter a model ID directly or choose **Browse available models**
to load the catalog. Type to filter, use the arrows to move, Enter to select
and Esc to go back.

Try a read-only task first. Enter these lines one at a time inside LUNA.

```text
/plan
Find the two most recent reports in this directory and summarize what changed.
```

When you are ready to edit, enter `/confirm` and then `/act`. For example,
ask LUNA to save the comparison to `changes.md`. Review the proposed write
before approving it.

| Command | What it does |
| --- | --- |
| `/display` | Choose compact or full tool output. |
| `/fs` | Show the project file tree. |
| `/init` | Create a project guide in `LUNA.md` if it doesn't exist. |
| `/sessions` | Reopen a conversation for the current directory. |
| `/sessions --all` | Find conversations across projects, including moved directories. |
| `/help` | List commands. |
| `/quit` | Close the session and exit. |

Use `/display compact` (the default) for one-line calls with key arguments and errors or
`/display full` for argument, result and diff previews. Both modes keep
approval prompts visible. LUNA saves the choice in `~/.luna/cli/setting.toml`
and applies it from the next turn.

LUNA saves conversations under `~/.luna/sessions/<uuid>/`. The CLI calls the
agent directly. Files and history stay on disk, and the configured provider
handles model requests.

**Shell access.** LUNA and its subagents can run Bash on Linux or PowerShell
on Windows with your account's filesystem and network access. Shell commands
can affect files outside the project and have no rollback checkpoints.
`/confirm` prompts before each write tool or shell call. Switching to `/plan`
blocks new shell calls but leaves existing tasks running. Use `/shell tasks`
and `/shell stop <task_id>` to manage them, even in Plan mode. Closing the
session stops its tasks. See the [shell reference](openwiki/tools/host-shell.md).

## Project memory

Use `LUNA.md` in the project root to share conventions across conversations.
Run `/init` in Act mode to have LUNA inspect the project and draft a short
Markdown guide. Review the write in `/confirm` mode. If `LUNA.md` already
exists, even if it's empty, `/init` leaves it unchanged. In Plan mode you
can preview a proposal, then run `/act` and repeat `/init` to save it.

You can also start with a single preference. For example:

```text
Remember to report revenue in millions of euros for this project.
```

Once the file exists, LUNA may update it as you clarify lasting preferences.
A request like “Use whole euros for this table only” takes precedence
without changing the default. You can edit the file yourself. Start a new
conversation to pick up manual edits; an active conversation may still use
an earlier copy. Removing a fact from the file doesn't erase it from chat history.

Keep the guide short and free of secrets. LUNA includes up to 32 KiB of the
file in requests to the configured model provider.

## Update or uninstall

For an npm installation, run `npm install -g luna-core@latest` to update or
`npm uninstall -g luna-core` to remove the CLI. Your settings and sessions
remain in `~/.luna/`.

If you installed **both** local preview tarballs globally on Linux, remove
both packages from the original npm prefix before switching to the public release.

```sh
npm uninstall -g luna-core luna-core-linux-x64
npm install -g luna-core@latest
luna setup
```

If you used a custom `--prefix`, supply it again when uninstalling.
For standalone installations, extract the new release into a fresh directory
and launch the new executable.

When upgrading from before 0.4.0, run setup again. Older conversations without
a saved model binding open in read-only mode. Use `/reset` to start a new one.
For 0.2.1 or earlier, read the [legacy migration instructions](#legacy-migration)
before starting LUNA.

### Legacy migration

When upgrading from 0.2.1 or earlier, stop every old CLI and server before
starting the new writers. If you need an old workspace, copy it first. The
one-time cutover command deletes recognised legacy conversations, including
their workspaces and attachments:

```console
python -m core.agent.cutover --retire-legacy
```

If a process exits during session creation, stop all CLI and server processes and rerun
the same command to remove abandoned staging directories.

## Run from source

You need **Python 3.11** and a reachable LLM provider. From the repo root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

With the environment active, switch to your project directory and run the CLI.

```powershell
python -m cli
```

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

The [release workflow](.github/workflows/release.yml) tests both builds on
native runners. Manual runs produce private npm tarballs. Pushing a release
tag also prepares publishable tarballs and a GitHub Release draft with the
standalone archives and checksums. The separate [npm workflow](.github/workflows/publish-npm.yml)
publishes the verified packages for that tag with npm Trusted Publishing.

### Test local npm packages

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

## Documentation

Full documentation lives in [`openwiki/`](openwiki/quickstart.md) — start with the
[quickstart](openwiki/quickstart.md) for a task map, or the
[architecture overview](openwiki/architecture/overview.md) for the big picture. The wiki is
generated and kept in sync with the code by [OpenWiki](https://github.com/langchain-ai/openwiki).
