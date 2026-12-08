# 007. Run the CLI from any directory

- id: 007
- status: seed
- source: own
- value: high

## Why

The CLI always works in one fixed place: `~/.luna/cli/dev/`. There is a single session with
a hardcoded id, and the folder you start `luna` from does not matter. To work on files you
first copy them into the zone with `/attach`. You cannot keep separate sessions for separate
projects, and you cannot point the agent at a folder you already have.

The goal is to start `luna` inside any folder and have the agent work there, the way a
developer uses a coding agent inside a repository.

## Decisions

Remove filesystem checkpoints and rollback from LUNA, including their CLI and web
controls. Idea 007 does not require a replacement undo mechanism. This records the
decision; the current implementation still takes snapshots.

CLI project sessions use the exact launch directory as the working zone and as
the project for `/sessions`. Launching from a subdirectory selects that subdirectory
even inside a Git repository. CLI and local web
share durable sessions under `~/.luna/sessions/<uuid>/`. Several conversations can use
the same project. A standalone web chat can use a workspace inside its session directory.

Drop LUNA's automatic use of `notes/decisions.md` for 007: stop creating the
decision log and injecting it into the agent context.

Attachments belong to the conversation that received them and are stored under
its session directory. CLI and web can both access them when opening that UUID.
Other sessions cannot list, read, or modify those attachments through LUNA,
even when they use the same project directory.
PathScope enforces read-only access to attachments for agent file tools. When asked
to edit an attachment, the agent saves the edited result as a separate working file.

File tools resolve ordinary relative paths from the calling agent's working zone.
Use `luna://attachments/<name>`, `luna://outputs/<name>`, and
`luna://subagents/<id>/artifacts/<name>` for LUNA-managed resources. PathScope
resolves these addresses in the current session and enforces the caller's permissions.
Main-agent and subagent system prompts must explain both forms with examples.
The attachment listing, truncation hints, and delegation results should supply the
same addresses the file tools accept.

For external project workspaces, reserve the canonical `LUNA_HOME` tree. Reject a
project root inside it (including the home itself) at creation and rebind. When
the project is an ancestor of `LUNA_HOME`, omit the service tree from directory
listings and recursive searches, deny direct access including via symlinks, and
reject recursive mutations of ancestors that would affect it. Apply the same
boundary to project file browsing in the web UI. Internally managed web workspaces
and subagent zones under the session directory still allow ordinary paths within
their assigned root. Resolve session resource addresses separately under their
explicitly granted roots and permissions. Shell commands run with the OS user's
permissions; this file-tool policy does not sandbox the shell.

Each CLI launch starts a new conversation. The `/sessions` command lists saved
conversations associated with the current project directory through session metadata
and lets the user switch to one by UUID. Persist the new CLI conversation on its first
durable action, such as sending a message or attaching a file. Opening the CLI and
immediately switching sessions or exiting leaves no empty session on disk.

If a project directory moves, the user can still read the conversation and explicitly
rebind the selected session to an existing directory in either interface. Update only
that session's project path. Its UUID and history are preserved; other conversations
keep their own bindings. The CLI can find the session across projects via `/sessions --all`.

The transition is a clean start. Discard legacy CLI and web session data, including
old histories, attachments, workspaces, and checkpoints. Do not import legacy
sessions or configuration. Cleanup is specific to legacy data during the transition;
ordinary startup preserves sessions created in the new format. Keep the repository-root
`.env` on disk and stop loading it automatically.

Starting a turn and rebinding a project directory acquire the same interprocess
lock for the session UUID. After acquiring it for a turn, reload the project binding
and history. Hold the lock through completion of the turn and its durable writes.

Starting the web server preserves existing sessions. SessionManager discovers saved
conversations from session metadata on disk and keeps running agents in memory.
A conversation can continue in either interface after a turn finishes. The interface
that started a turn handles it through completion, including pending confirmations. Live streaming stays in the originating interface.
The other interface can refresh saved history after the turn. This version has no
shared event bus between the CLI and the web server.

If the executing process exits unexpectedly during a turn, reopening the session
in either interface shows the saved portion of the conversation and marks the turn
as interrupted. Completed file changes persist. The user decides whether to continue.

On normal CLI exit, the CLI stops its active turn and waits for cleanup of all
shell tasks and child processes it manages, including background tasks started
before switching conversations. Each CLI instance cleans up its own processes.
Guaranteed child-process cleanup after the CLI is forcibly killed is outside 007.

Use the existing per-user `~/.luna/` as the shared home for CLI and web settings.
Session construction must support user-wide provider credentials and, in future,
MCP server registrations and enabled plugins across projects and conversations.
At the start of each turn, both interfaces use the current user settings for the
provider, model, and enabled tools, including in an already-open conversation.
An in-progress turn keeps the configuration it started with.

Store user-wide provider keys in `~/.luna/.env` with owner-only access. Process
environment variables take precedence over values in that file. CLI and local web
use the same lookup, starting with `OPENROUTER_API_KEY`. Session metadata contains
no copies of provider keys. Store non-secret user settings in `~/.luna/config.toml`,
shared by the CLI and local web across all projects. Project-level configuration
and overrides are outside the scope of 007.

Browser implementation and browser-level acceptance belong to [015](015-luna-web-frontend.md).
For 007, verify web behaviour through the local HTTP and SSE endpoints alongside the CLI.

## Phase specifications

The following drafts are ordered for delivery. Refine each contract against the preceding implementation before starting that phase.

- [007.1 · Retire filesystem checkpoints and automatic decision notes](../../specs/007-cli-any-directory/01-retire-checkpoints.md)
- [007.2 · User home and settings at turn boundaries](../../specs/007-cli-any-directory/02-user-settings.md)
- [007.3 · Working directories and session resource addresses](../../specs/007-cli-any-directory/03-workspace-resources.md)
- [007.4 · Durable session catalog and clean transition](../../specs/007-cli-any-directory/04-durable-sessions.md)
- [007.5 · Exclusive turns, interruption and process cleanup](../../specs/007-cli-any-directory/05-turn-ownership.md)
- [007.6 · Project sessions in the CLI](../../specs/007-cli-any-directory/06-cli-project-sessions.md)
- [007.7 · Web sessions and CLI-to-web handoff](../../specs/007-cli-any-directory/07-web-handoff.md)

## Acceptance across phases

Run the full offline pytest suite after each phase. Prepare live scenarios and their
expected results alongside the behaviour they cover. Run DeepEval only during final
acceptance of 007. On the final revision, both the full offline suite and all existing
and new live scenarios must pass.

## What changes

Today the CLI paths are fixed in `cli/config.py` (`SESSION_ROOT`,
`SESSION_ID`, `SESSION_DIR`). They sit under `LUNA_HOME` in `core/config.py`, which is
deliberately not configurable. `.env` is read from the repository root, not from the
current directory.

## Why this is LUNA

LUNA is filesystem-first. The working zone is a folder, and session state is files. Letting
that folder be one the user already has fits the model without adding a database or a
server process.

## Out of scope

- Taking over an in-progress turn from another interface.
