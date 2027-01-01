# Changelog

All notable changes to LUNA are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Ask `grep` for nearby lines with `context`, unique paths with `files_only`, or
  a limit across all files with `max_results`. Use `ls(details=true)` to see
  file sizes in bytes and UTC modification times.

- Use `rm` to remove an empty directory. It refuses non-empty directories,
  working zone roots and paths redirected through links.

### Fixed

- `ls` and `find` distinguish a missing path from a file passed as a directory.
  The `find` description explains that results include files only.

### Changed

- Publish `luna-core`, `luna-core-linux-x64` and `luna-core-windows-x64` with npm
  Trusted Publishing (OIDC) from the `Publish to npm` workflow.
- Check the npm registry for a newer stable CLI at startup so the update hint
  matches `npm install -g luna-core@latest`.

### Fixed

- Point changelog links for v0.3.0, v0.2.1, v0.2.0, v0.1.1 and v0.1.0 at the
  tagged source tree. Those versions have git tags and no GitHub Releases.

### Fixed

- Send `strict: false` for ordinary tools on OpenAI-compatible Responses
  connections, matching the OpenAI account adapter. Optional arguments stay
  optional even when the installed `langchain-openai` still omits `strict`.

## [0.4.3] — 2026-12-26

### Added

- Save project conventions in `LUNA.md` at the workspace root. Run `/init` to
  create a guide if none exists, or ask LUNA to remember a specific preference.
  Normal file permissions and confirmations apply.
- The main agent loads project guidance once when it starts. A new conversation
  picks up edits. The active conversation keeps its original copy and can read
  the file to resolve conflicts. Subagents receive no automatic copy. LUNA warns
  above 8 KiB and includes at most 32 KiB of guidance automatically.

### Changed

- LUNA now uses English prompts by default and replies in the user's language
  unless asked otherwise. Bundled prompts include matching Russian versions.
  Custom subagents can use `agent.en.md` or keep their existing `agent.md`.

## [0.4.2] — 2026-12-21

### Added

- Show a manual update hint when GitHub has a newer stable release.
- Choose tool output with `/display`. The default compact view shows key arguments
  and errors. Use `/display full` for argument, result and diff previews. LUNA
  remembers your choice across sessions.
- Verify npm installation, upgrades and rollbacks in GitHub Actions.

### Changed

- Enter an OpenRouter model ID directly or load the catalog on demand. Search
  as you type and scroll through long menus.
- Prepare session history using the bound provider’s API rules. Responses replay
  preserves tool links without reusing stale item IDs. Existing journals remain unchanged.
- Configure the live DeepEval agent and judge in `tests/evals/evals.env` independently
  of the CLI. Both use the same OpenAI or OpenRouter key with distinct models.
  Remove any old `EVAL_JUDGE_MODEL` entry from the repository’s root `.env`.

### Security

- Mask API keys entered during setup when `TERM` is `dumb` or `unknown`.
  Earlier versions could echo typed keys in these terminals.

### Fixed

- Keep Chat Completions stream metadata intact when a provider repeats the finish chunk.
- Preserve the OpenAI SDK response flag for non-streaming requests.
- Block approval when the terminal is too small to show the full choice label.
- Ignore stale npm staging markers when publishing an upgrade.

## [0.4.1] — 2026-12-19

### Fixed

- Rename the Windows x64 package to `luna-core-windows-x64` after npm rejected
  the previous name. The install command remains `npm install -g luna-core`.
- Allow up to 30 minutes per package for npm to process uploads. When resuming
  a partial release, wait for pending uploads and verify published packages
  against the local archives before continuing.

## [0.4.0] — 2026-12-18

### Upgrading

Run `luna setup` if you used the previous configuration format. Open existing
conversations with `/sessions`. You can read conversations without a saved model
binding and start a new session to continue working.

### Added

- Download a standalone archive for Linux x64 or Windows x64 from the release
  assets. Extract the entire archive and run `luna/luna` or `luna\luna.exe` from
  your project directory. The archive includes Python and the CLI dependencies.
  Use `SHA256SUMS` to verify the download.
- Package the CLI for npm as `luna-core` with a matching native dependency for
  each platform. Once published to npm, install with `npm install -g luna-core@0.4.0`
  and run `luna`.
- Connect OpenAI, Anthropic, OpenRouter, Ollama or an OpenAI-compatible server
  in the first-run wizard, `luna setup` or `/setup`. Each new session keeps its
  provider, endpoint, protocol and model when you change the default.
- Verify archives, shell execution, session replay and npm installs on native
  Linux and Windows runners before preparing a draft GitHub Release.

### Changed

- GPUStack and vLLM share the OpenAI Compatible connection. The previous vLLM
  reasoning stream patch has been removed. See the [compatibility warning](https://github.com/mtalak509/LUNA.AI/blob/v0.4.0/openwiki/integrations/llm-providers-and-config.md).

### Fixed

- Open private settings files on Windows using the correct pywin32 flag and
  include the timezone module required by the frozen executable.
- Keep Esc and Ctrl+C available during a turn when the live renderer wraps terminal output.

### Removed

- Removed `/history`. Opening a conversation through `/sessions` displays the saved
  messages with Markdown formatting and tool previews.

## [0.3.1] — 2026-12-13

### Removed

- Removed built-in knowledge base search and reference retrieval from Core, along with
  the Qdrant client and FastEmbed dependencies. Existing RAG settings are ignored.
  Local file search remains available.

## [0.3.0] — 2026-12-13

LUNA Core now runs directly in your project directory through the CLI. You can close the
terminal, return to the same project and pick up a saved conversation with `/sessions`.

### Upgrade from 0.2.1 or earlier

**Back up any workspaces and attachments you want to keep.** Stop all running LUNA
CLIs and servers before switching versions. The one-time cleanup command
`python -m core.agent.cutover --retire-legacy` **deletes** recognized legacy
conversations, including their workspaces and attachments. It does not import them
into the new session catalog. See the [upgrade instructions](README.md#how-to-run).

### Added

- **Project sessions.** The first message or successful attachment saves a conversation
  under `~/.luna/sessions/<uuid>/`. Use `/sessions` to list conversations for the current
  project, `/sessions --all` to search across projects and `/history` to review the
  selected conversation.
- **Moved projects.** Use `/rebind [directory]` to confirm a new project location while
  keeping the conversation history and attachments.
- **Per-user settings.** Choose a provider, model and enabled tools in
  `~/.luna/config.toml`. Store provider keys in an owner-only `~/.luna/.env` file.
  Environment variables take precedence. LUNA reads settings at the start of each turn.

### Changed

- **File access.** Relative paths now refer to the project you launched LUNA in.
  Attachments and saved tool output stay outside the project and are available through
  `luna://attachments/` and `luna://outputs/`.
- **Session lifecycle.** `/reset` starts a new conversation and keeps the previous one.
  Background tasks in the previous session can keep running until stopped or the CLI exits.
  Only one process can run a turn in a given conversation at a time.
- **Installation.** Run `python -m pip install -r requirements.txt` from the repository
  root. This installs LUNA and resolves the runtime dependencies declared in
  `pyproject.toml` instead of using a frozen list of packages.

### Fixed

- **Interrupted turns.** LUNA recovers incomplete journal entries and records interrupted
  tool calls so reopening a conversation does not replay them.
- **CLI version.** Editable installs now display the version from the checkout even
  when launched outside the repository.
- **Package builds.** Rebuilding a wheel no longer includes deleted modules left in a
  previous build directory.

### Security

- **Provider credentials.** LUNA checks that only the current user can access
  `~/.luna/.env`. On Linux and macOS, use `chmod 600 ~/.luna/.env`. On Windows,
  restrict file permissions to your account. LUNA no longer loads provider keys from
  a project's `.env` file.

### Removed

- **Server distribution.** Core no longer ships the `luna-web` command, FastAPI server,
  HTTP and SSE endpoints, Dockerfile or Docker Compose configuration.
- **Checkpoints and automatic decision notes.** File changes no longer create snapshots.
  The `/cp` and `/undo` commands have been removed. Use version control or backups to
  recover earlier file contents.

## [0.2.1] — 2026-11-10

### Added
- **Host shell** — one `shell` tool for main agents and subagents: `run`, `status`,
  `output`, `stop`. Bash on Linux and PowerShell on Windows run with full host-user filesystem
  and network access. Foreground/background tasks share a session manager with process-tree
  cleanup, timeouts, bounded disk logs and byte-offset output pagination. No shell checkpoints.
- **User task controls** — `/shell tasks`, `/shell stop <task_id>`, and session-scoped HTTP
  list/stop endpoints work independently of agent permission mode. CLI shell results show task
  status, exit code and output continuation metadata.
- **Live eval** — one DeepEval scenario starts, polls and stops a background shell command.

### Changed
- **Shell permissions** — Plan hides and blocks every shell action; Confirm asks before every
  invocation through the existing decision gate. Subagents inherit the parent's decision mode
  for all tools, including file writes. Background tasks survive answers and Plan transitions;
  session close/reset/delete and server shutdown stop them.

## [0.2.0] — 2026-11-08

### Added
- **Tool output limit** — `read`, `grep`, `find` and `ls` cut output over 2000 lines or 50 KB
  and end it with a `[вывод обрезан: …]` note. Each tool declares its cut (`head` / `tail`) with
  the `@truncate_output` decorator. The full output of `grep` / `find` / `ls` is saved to
  `.truncated_outputs/` in the agent's zone and the note gives the path; `read` points to
  `offset` / `limit` instead. The folder is readable by `read` and hidden from `ls` / `find` /
  `grep`.
- **Dependencies** — `prompt_toolkit` and `rich` are now direct dependencies.
- **Live end-to-end evaluations** — DeepEval scenarios exercise text editing and continued
  reading of truncated tool output against a real LLM. Checks cover workspace state, tool calls,
  arguments and answer correctness. The separate OpenRouter judge requires `EVAL_JUDGE_MODEL`
  and reports its billed cost. Install the `eval` extra to run these integration tests; they
  are excluded from the default offline test run.

### Changed
- **File tools renamed and split** — the file layer is now `read`, `write`, `edit`, `ls`,
  `find`, `grep`, `rm` (was `read_file`, `write_file`, `edit_file`, `list_files`,
  `search_files`, `delete_file`). `search_files` is split in two: `find` matches file names by
  glob, `grep` matches lines by regular expression and reports `path:line: text`. `read` takes
  `offset` and `limit` to return a window of lines. Zone scoping, checkpoints on writes and the
  hidden `.runtime/` work as before. Prompts and docs teach the new names — breaking for any
  prompt or client that calls tools by the old names.
- **CLI rebuilt on prompt_toolkit and rich** ([planning/ideas/archive/004](planning/ideas/archive/004-cli-prompt-toolkit-rich.md)).
  The REPL keeps every command and mode and now has: streamed markdown answers; one line per tool
  call with a short result, long results cut; a colored diff for `edit`; a framed, indented
  subagent block; a spinner with elapsed time; Esc / Ctrl+C to stop the running turn without
  leaving the CLI; arrow-key menus for agent confirms and choices ("yes, don't ask again" switches
  to Accept-all); input history across runs, multi-line input, completion of `/commands`, their
  arguments and `@` workspace files; Shift+Tab for Plan/Act; a status line with modes and model.
  Without a terminal it falls back to plain input.
- **CLI language** — interface messages, help and prompts are now in English.
- **Documentation** — the hand-written `docs/` tree is replaced by the generated OpenWiki
  evidence index in `openwiki/`.

### Fixed
- **Truncated output protection** — `.truncated_outputs/` is read-only to file tools:
  `write`, `edit` and `rm` cannot modify or delete saved output.

### Removed
- **JSON tool layer** — `json_inspect`, `json_search`, `json_patch` and the `json_doc` module
  are gone. JSON is an ordinary text file: find a field with `grep`, read it with `read`,
  change it with `edit` or `write`.

## [0.1.1] — 2026-07-31

### Added
- **Attachments** — upload, list, download, and delete files under `workspace/attachments/`
  via HTTP (`/sessions/{id}/attachments`) and the CLI (`/attach`). Multipart upload needs
  `python-multipart`.
- **Attachments tab (web UI)** — the old Document tab is gone; the side panel manages
  attachments with multi-file upload (button and drag-and-drop), download, delete.
- **Download from the Files tree** — each file row has a ⤓ control; new
  `GET /sessions/{id}/fs/download?path=...` streams the file as-is (binary included, no
  UTF-8 / 1 MiB cap of `fs/file`).

### Changed
- **Patch chip in the feed** — labeled `json_patch` (the real tool name) and shows the file
  path from the event.

### Removed
- **`pointer` remnant** — dropped the unused “section pointer” path inherited from the parent
  project: `pointer` on `TurnRequest`, `run_turn` / `run_stream`, `AgentRuntimeContext`, and
  the REPL `/ptr` command. The value reached turn context but nothing read it (middleware,
  tools, or the web UI).

### Updated
- **documentation** — updated the interfaces.md file to reflect the new attachments API.

## [0.1.0] — 2026-07-23

First public release of LUNA — a personal work assistant for reading and editing documents and
files.

### Added
- **Agent core** — a single main agent running a think-act (ReAct) loop on LangChain
  `create_agent` / LangGraph. History is kept on disk (no LangGraph checkpointer), and long
  conversations are compacted once and reused so they stay inside the context window.
- **Subagents** — the main agent can hand a self-contained sub-task to a specialist via
  `delegate_to_subagent`. Subagents run in-process (asyncio) with a cold context and their own
  folder, and return `{summary, artifacts}` as advisors — they never edit the main documents.
- **Tools** — one flat, shared tool pool: file tools (read / write / edit / list / search /
  delete), structural JSON tools (`json_inspect` / `json_search` / `json_patch`) for working with
  large documents without loading them wholesale, an optional two-step knowledge-base search
  (Qdrant, off by default), and human-in-the-loop tools (`ask_user` / `select_from_options`).
  Documents are arbitrary JSON addressed by path — there is no privileged document and no domain
  schema.
- **Safety modes** — Permission (Plan / Act) hides and blocks write tools in read-only mode;
  Decision (Confirm / Accept-all) gates every write on your approval.
- **Checkpoints and undo** — every successful write snapshots the workspace; restoring a
  checkpoint rewinds both the documents and the conversation.
- **Interfaces** — a self-contained CLI REPL (`python -m cli` / `luna`) and a FastAPI server
  (`core.app.server:create_app`) that serves a built-in web UI and streams turns over
  Server-Sent Events. The server holds many sessions per process, each isolated on disk under
  `~/.luna/`.
- **LLM providers** — `LLM_PROVIDER` selects `gpustack` (vLLM via GPUStack, Responses API),
  `openrouter`, or `ollama`, all built on one OpenAI-compatible client. The package version is
  read from installed metadata (`cli/banner.py`), with `pyproject.toml` as the single source of
  truth.

[Unreleased]: https://github.com/mtalak509/LUNA.AI/compare/v0.4.3...HEAD
[0.4.3]: https://github.com/mtalak509/LUNA.AI/releases/tag/v0.4.3
[0.4.2]: https://github.com/mtalak509/LUNA.AI/releases/tag/v0.4.2
[0.4.1]: https://github.com/mtalak509/LUNA.AI/releases/tag/v0.4.1
[0.4.0]: https://github.com/mtalak509/LUNA.AI/releases/tag/v0.4.0
[0.3.1]: https://github.com/mtalak509/LUNA.AI/releases/tag/v0.3.1
[0.3.0]: https://github.com/mtalak509/LUNA.AI/tree/v0.3.0
[0.2.1]: https://github.com/mtalak509/LUNA.AI/tree/v0.2.1
[0.2.0]: https://github.com/mtalak509/LUNA.AI/tree/v0.2.0
[0.1.1]: https://github.com/mtalak509/LUNA.AI/tree/v0.1.1
[0.1.0]: https://github.com/mtalak509/LUNA.AI/tree/v0.1.0
