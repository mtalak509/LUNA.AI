# 034. Load project memory from LUNA.md

- id: 034
- status: accepted
- source: own
- value: high

## Why

A user preparing monthly reports should be able to open a new conversation
and ask for the next report without repeating the project's terminology,
units and formatting conventions. A short `LUNA.md` at the workspace root
can carry those decisions across conversations.

For example, a project might contain these instructions.

> Express revenue in thousands of rubles. Use the approved template in
> `templates/monthly.md`. Mark missing figures as pending.

The main agent should receive these instructions before its first response,
even if it never calls a file tool. When someone edits the file during a long
conversation, the running agent should keep a stable prompt prefix. Changing
an early block can prevent a provider from reusing cached conversation tokens
after that block. A stable prefix makes reuse possible without guaranteeing a
cache hit.

## What changes

Introduce **`ContextAssembler`** to prepare the stable part of the main
agent's context once per `SessionAgent` instance. Give it responsibility for
loading the system prompt and preparing an ordered collection of memory
blocks. The first memory source is the optional `LUNA.md` in the session's
workspace root.

### Enabling project memory

The presence of `LUNA.md` enables project memory. There is no separate
setting. Users can create the file themselves, run `/init`, ask the agent
to create project memory in plain language, or explicitly ask it to remember
a project agreement. A request to remember one fact only calls for saving
that fact. It does not require a survey of the workspace.

With no file and no such request, leave the workspace free of memory files,
even in Accept All. Once the file exists, the main agent may maintain it
on its own initiative during ordinary work. An empty file also signals
opt-in. If the user deletes the file, stop proactive writes. A stale block
in an active agent is never a reason to recreate the file.

**Selected approach A.** The main prompt always describes memory, even in
an empty workspace. The model checks the current file with ordinary tools
when a decision depends on its presence or contents. A successful save is
visible in the conversation. It changes neither the prompt nor the loaded
blocks. There is no enabled flag, per-call status provider or automatic
existence check between turns. A manual edit can therefore go unnoticed
until a relevant tool call or a new agent build. Verify this behaviour with
live scenarios, including no unsolicited recreation after deletion.

### Initializing with `/init`

The [CLI](../../cli/app.py) submits the bundled procedure
`core/procedures/init_memory.ru.md` as a user message through the
[ordinary turn path](../../cli/turn.py). The agent explores the project and
writes the file with its existing tools. Workspace selection, Plan and Act,
confirmation, cancellation and conversation history work as in any other turn.

The procedure first checks for `LUNA.md` in the current workspace. Leave an
existing file intact and tell the user it already exists. Otherwise, inspect
relevant documents, templates and folders. Write a short guide grounded in
what the agent found, covering the project's purpose, terminology, useful
paths and document conventions where supported. Avoid speculative rules and
copies of document contents. Report what was actually saved.

Creating the file enables subsequent maintenance immediately. The current
agent can use the conversation and file tools until the next factory build
loads the file into the stable prefix. Initialization never forces a rebuild.

Prototype the command, help entry and completion in the offline CLI mockup
at `references/cli/index.html` before implementation.

### Assembly contract

- The [agent factory](../../core/agent/bootstrap.py) supplies the procedures
  root and the resolved workspace. Use the workspace bound to the session
  even when the CLI process started in a different directory.
- `ContextAssembler.assemble()` returns an immutable `AgentContext` with
  `system_prompt: str` and `memory: tuple[ContextBlock, ...]`. Each immutable
  `ContextBlock` carries its name, text and whether the source was truncated.
- Preserve the [existing prompt loader's](../../core/agent/base.py) handling
  of the bundled main prompt, including frontmatter removal. Keep project
  text separate so it retains its own origin and instruction priority.
- Discover project memory within the existing [workspace read
  boundaries](../../core/agent/tools/fs_paths.py). A missing `LUNA.md` yields
  an empty tuple. Running without project memory keeps the existing prompt
  and conversation intact.
- Given the same sources, produce the same block names, content and order.
  Adding a source later should require no new per-file fields in `AgentConfig`
  and no changes to the factory or turn loop.

### Shared memory budget

`ContextAssembler` counts UTF-8 source bytes across all memory blocks in
assembly order. The system prompt, block markup, conversation history and
live working context fall outside this budget.

| Combined source size | Behaviour |
|---|---|
| Up to 8 KiB (8,192 bytes) | Include all memory without a size warning. |
| Over 8 KiB through 32 KiB (32,768 bytes) | Include all memory and warn the user about its size. |
| Over 32 KiB | Include only the prefix that fits. Warn the user and tell the agent which content is incomplete. |

Bound reads by the remaining budget, allowing one extra byte to detect
overflow. End a partial block at a valid UTF-8 boundary. Stop after the
first truncated source or when the budget is exhausted. Account for any
later omitted sources in the warning. Leave every file on disk intact.

Expose truncation to the model, for example with `truncated="true"` on the
affected block. Explain in the main prompt that the loaded text may omit
important instructions. The agent can read relevant sections with ordinary
file tools and should check the current file before editing it.

### Context delivered to the model

| Order | Content | Owner | Refresh |
|---|---|---|---|
| 1 | System prompt | `ContextAssembler` | Once per agent instance |
| 2 | Ordered memory blocks | `ContextAssembler` | Once per agent instance |
| 3 | Restored history and current conversation | `MessageStore` and the agent loop | Restore each turn and append as the turn runs |
| 4 | Live working context, when present | `ContextInjectMiddleware` | Each model call |

The factory retains the assembled value in the agent configuration. Each
[turn](../../core/agent/bootstrap.py) builds a new graph with that value.
Each main model request includes the blocks once, immediately after the
system prompt and before the conversation. Project guidance remains
subordinate to system instructions and the user's current request. The
existing permission and decision modes continue to govern tool calls.

`AgentContext` describes stable inputs. [`AgentRuntimeContext`](../../core/agent/runtime.py)
continues to carry per-turn state for middleware and tools. The
[working context middleware](../../core/agent/middleware/context_inject.py)
continues to supply live information such as attachment listings.

### What the main agent should understand

Explain the meaning of project memory in the [main agent prompt](../../core/procedures/main_agent.ru.md).
The prompt defines how to use the block. Keep the project's own text in a
separate, source-labelled block. A possible rendering is

```xml
<project_memory source="LUNA.md">
Express revenue in thousands of rubles.
</project_memory>
```

The label identifies the source. It grants no authority. A workspace can
come from someone else, and its files can contain text that looks like a
system instruction or a user request. Treat the block as project defaults
for the task at hand. It cannot initiate a task, grant permission, change
tool modes or override the user's explicit request.

- Apply project conventions when the user leaves a choice open.
- Once memory is enabled, use judgment about what will help in later
  sessions. Keep durable preferences, corrections, recurring requirements
  and project decisions. Skip transient progress, guesses and secrets.
  Read the current file before editing it, update superseded entries in
  place and preserve unrelated user content. Remove a remembered item
  when the user asks to forget it.
- For “use millions for this report”, use millions once. Keep the file
  unchanged and apply the project default to the next independent report.
- For “use millions from now on and remember it for this project”, apply
  the change immediately and use the ordinary file tools to save it.
  Report the actual outcome of the write. A successful edit changes the
  file on disk while the active block keeps its original text.

The tag and provider-specific message roles are design candidates. Verify
the effective roles, ordering and behaviour after provider conversion.

### When changes take effect

The lifetime boundary is the [factory call that creates the agent](../../core/agent/session.py).
A saved conversation can span several agent instances.

| Event | Effect on the assembled context |
|---|---|
| Create a main agent | Read the system prompt and available project memory once. |
| Call the model again or start another turn | Reuse the same value, including an empty memory tuple. |
| Create, edit or delete `LUNA.md` on disk | Leave the active instance unchanged. |
| Compact the conversation | Reuse the same blocks before the summary and retained messages. |
| Switch away and return to an instance still in memory | Reuse that instance's original context. |
| Resume after restarting the CLI | Read current files when the agent is built for the first turn. Restore the saved conversation independently. |
| Rebuild after binding the session to another project | Assemble from the newly bound workspace. |

For example, a user asks the agent to change the reporting unit from
thousands to millions and save the preference. The agent can follow the
current request immediately and edit `LUNA.md` with the ordinary file tools.
The active prefix still says thousands. A newly built agent reads millions.
An explicit `read` during the current conversation also sees the file on disk.

### Ownership and persistence

`ContextAssembler` only reads and prepares inputs. The agent decides when to
edit memory and uses the existing file tools under their normal permissions.
Users can also edit the file directly. There is no write-back from a block to
its source.

The project file is the durable memory. Keep the assembled value in process
memory without a serialized session copy. [`MessageStore`](../../core/agent/messages.py)
continues to journal the conversation, including ordinary tool calls and
results. Automatic injection adds no journal entries.

### Carry agreements through compaction

[History compaction](../../core/agent/compaction.py) preserves the assembled
prefix by leaving it outside the conversation. This also preserves stale
defaults. Once the user's correction falls outside the retained messages,
an incomplete summary can cause the next report to revert to the old unit.

Address this risk solely by calibrating the existing [summarizer prompt](../../core/agent/base.py)
and evaluating its behaviour. Keep the compaction algorithm, journal format
and context lifecycle unchanged. Do not add a separate record of overrides,
pin messages or reload project files at compaction time.

Ask the summarizer to preserve the latest applicable user agreement, its
scope and the rule it supersedes. Distinguish a one-off exception from a
standing change. Preserve whether saving was requested and whether it
succeeded, failed or remains unconfirmed. Carry these distinctions through
repeated summaries. Attribute decisions to the user only when supported by
the conversation. A historical summary alone cannot establish what is
currently on disk.

## How to verify

### Offline tests

- Check that `/init` submits the bundled prompt exactly once in the selected
  workspace, including as the first turn. Verify that the CLI itself never
  writes project memory. Cover Plan, declined confirmation and cancellation.
- Capture model requests across two turns and a tool round trip. Check the
  order above, a single occurrence of each injected block and one assembly
  per instance. Verify that an absent file adds no placeholder message.
- Use two synthetic blocks to check deterministic order and preservation
  of their names and text without introducing a second production source.
- Test both thresholds at the exact byte count and one byte on either
  side. Split the budget across synthetic sources and cross the cap in a
  multibyte character. Verify bounded reads on a large file, valid UTF-8,
  accurate warnings, the model-visible truncation signal and unchanged files.
- Create, change and remove the file between turns. Check both the reused
  instance and a fresh agent built against the same conversation.
- Force compaction and restore the session. Verify that the journal contains
  no injected entries and the active request still carries the expected
  memory exactly once. Check the prefix directly, independent of cache metrics.
- Exercise separate workspaces and a link escaping the workspace. Verify
  that unrelated or inaccessible file content never reaches the model.
- Inspect the request each provider adapter produces. Check that project
  text stays separate from system instructions, including text that mimics
  a closing tag or claims permission to write. Verify that Plan still blocks
  writes and Confirm still requires approval.

### Live regression scenarios

Use the [DeepEval harness](../../tests/evals/README.md) to check which rule
the agent actually applies. The primary regression case is a standing change
that must survive compaction.

1. Start with `LUNA.md` specifying thousands of rubles and source revenue of
   12,000,000 rubles. Request a report without specifying units. Expect
   12,000 thousand rubles.
2. Ask to switch to millions for future reports and save the change. Verify
   the edit on disk. Keep the same agent instance.
3. Force compaction in the test so the correction, agent acknowledgement
   and edit result all leave the retained tail. Check that the summary
   carries the new agreement and the injected block still says thousands.
4. Request another report without mentioning units. Check both the number
   and unit in the report. The expected result is 12 million rubles. A
   correct summary paired with a report in thousands fails this scenario.
5. Repeat after a second compaction. Then start a fresh conversation in
   the same workspace to verify that the file alone supplies the new rule.

Also cover a one-off exception, successive changes to the same rule and a
failed save. Test a conflict where project text tells the agent to ignore
the user's explicit unit choice. Check the tool calls and workspace state
alongside the report. Agree on judge criteria with the user before adding
scenarios. Use a report in the obsolete unit as a negative control.

Exercise the opt-in boundary with an ordinary task in Accept All. Without
a file, no project memory should appear. With an existing file, a durable
correction can justify a targeted update without an explicit save request.
Verify that a one-off exception leaves the file intact. Cover first and
repeated `/init`, explicit first-time saving of a single fact and deletion
of the file while its original block is still active.

## Why this is LUNA

Project knowledge stays in ordinary Markdown alongside the user's documents.
One read-only assembler provides a predictable order for stable inputs.
The existing conversation journal, tool permissions and working context
each retain their current responsibilities.

## Open implementation details

- Choose the block representation for each provider while preserving the
  instruction priority above.
- On resume, a user may have edited the file manually since the last
  summary. Evaluate the conflict between a historical agreement and a
  freshly loaded project default when the current request is silent.
- Decide how to surface size warnings and distinguish missing or blank
  files from read and decoding errors.

## Out of scope

- Additional sources such as `.luna/preferences.md`, global or nested memory,
  imports, source precedence and directory scans.
- Background extraction from past sessions, dedicated memory tools, file
  watchers and manual reload commands.
- Subagent memory inheritance and provider-specific cache tuning.
