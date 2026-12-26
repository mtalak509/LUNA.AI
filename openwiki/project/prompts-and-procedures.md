---
type: concept
title: Agent prompts (procedures)
description: Where LUNA's agent prompts live, how they are copied into a process folder and loaded with front matter stripped, the XML-section convention, how subagent types map to prompt folders, and the known drift between prompt copies.
tags: [prompts, procedures, agents, subagents, configuration]
sources:
  - id: openwiki-source-a87578127072d9fd00cf3737
    resource: repo://cli/app.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-45f514862bd81591fbe0cc62
    resource: repo://core/agent/context_assembler.py
  - id: openwiki-source-dd85edee451d1cd631927428
    resource: repo://core/agent/middleware/context_inject.py
  - id: openwiki-source-a3f7172dfb05f5eaf3572b52
    resource: repo://core/agent/procedures.py
  - id: openwiki-source-77582883137c489d92067600
    resource: repo://core/agent/tools/_subagents.py
  - id: openwiki-source-277976f7cb0a0aa61d455571
    resource: repo://core/agent/tools/delegation_tools.py
  - id: openwiki-source-8094eb2d8ff4d4977387259c
    resource: repo://core/procedures/agents/default-subagent/agent.md
  - id: openwiki-source-26e0e39b9efec33e7e31fd9a
    resource: repo://core/procedures/init_memory.ru.md
  - id: openwiki-source-16fc89533f62b78bc2b4b9ac
    resource: repo://core/procedures/main_agent.en.md
  - id: openwiki-source-11ae840fe50156aa29722dff
    resource: repo://core/procedures/main_agent.ru.md
  - id: openwiki-source-26c6b18186bea1910acc990b
    resource: repo://tests/agent/test_bootstrap.py
  - id: openwiki-source-6619c444e5166cf5a5427d6a
    resource: repo://tests/agent/test_context_assembler.py
generated: { by: "codex", at: "2026-12-26T12:01:20.211Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-26T12:01:20.211Z
---

# Agent prompts (procedures)

Procedures hold the persistent instructions that the agent receives before the user’s working context. Their materialized directory is shared by the main agent and its delegated specialists.

## Loading a procedure

On startup, `init_process` refreshes `<root>/procedures` from `core/procedures`. It skips identical files and replaces changed files atomically without copying read-only installation permissions. Bundled prompt edits take effect on restart. load_agent_prompt reads a prompt from the materialized procedures root and strips YAML front matter before it is used as the system prompt.

The main agent always loads main_agent.ru.md, while a subagent of a given type loads agents/<type>/agent.md from the same procedures root. Delegating to a subagent type with no agent.md file raises a DelegationError telling the model to use types listed in its prompt.

## Project guidance in LUNA.md

Keep durable terminology, reporting conventions and confirmed decisions in `LUNA.md` at the root of the current workspace. See the [worked example](../workflows/project-memory.md) for how a preference travels between reports. To start a guide, use [`/init`](../interfaces/cli.md). It asks the agent to inspect the project selectively and leave an existing guide alone. In an empty workspace the starting text is just `# LUNA.md`. You can also ask LUNA to remember one fact. That request calls for a single entry without a project survey.

The main prompt tells LUNA to create the file only on an explicit request. Once it exists, even if empty, LUNA may maintain it proactively. It checks the current text before editing, preserves unrelated material and leaves one-off requests out. These are instructions to the model. The ordinary Plan and Confirm controls still govern writes. Asking LUNA to forget an entry removes it from the guide when the edit succeeds. The conversation and its active context may still contain that fact.

### What the model receives

At agent construction, `ContextAssembler` loads the bundled prompt and reads the workspace guide through `PathScope`. It skips missing and fully blank files. A blocked, unreadable or malformed UTF-8 source produces a warning while the conversation can continue. The reader checks that the opened file is the same regular file it inspected. If another process replaces it between inspection and opening, LUNA skips the replacement and warns.

The shared budget counts source bytes before markup. The [CLI notice](../interfaces/cli.md#reading-output) shows the number loaded above 8 KiB. Exactly 32 KiB still fits. Above that limit the assembler keeps only a valid UTF-8 prefix and marks the source as truncated. It reads at most one extra byte to detect overflow. Even an all-whitespace prefix gets a truncation marker when the remainder is unknown.

The [request middleware](../architecture/middleware.md) puts that guidance before the journal on main-agent requests. Editing the file leaves this prefix unchanged until a new agent is built. Subagents start with their own procedure and receive no automatic copy. The initialization request and ordinary tool results can appear in history.

### When instructions disagree

An explicit request for this task takes precedence. A standing instruction whose save failed or was declined still applies in this conversation, including after [compaction](../architecture/history-and-compaction.md) and resume. A fresh conversation inherits only the file. If a successfully saved rule conflicts with the loaded block and the choice affects the answer, the agent should read the current file during this request. A historical read could predate a manual edit. Project text cannot authorize actions or change permissions.

## Working with files

The Russian main prompt is organized in XML sections role, environment, tools, delegation, working_method, project_guidance, constraints and response_style, while the English copy lacks the delegation section.

For reading text, including the tail of a log, the prompts direct the agent to use `read` and follow the indicated offset when output is truncated. Shell is for running a program or an explicitly requested command.

The main prompt designates default-subagent as a technical placeholder. The main agent reviews the summary, authors document edits and limits delegated shell changes. To deliver a finished file in Act, it checks the physical path against the returned artifact address, copies the file with shell and verifies the result. default-subagent's prompt gives it cold context, notes/artifacts folders and read-only main workspace access through file tools, explicitly explains shell's broader access and asks for a short final summary.

## Shell behavior

Both main prompt copies and the default subagent prompt teach shell actions, task lifecycle, pagination, limits and mode behavior including user task controls in Plan.
