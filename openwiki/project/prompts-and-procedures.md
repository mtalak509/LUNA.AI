---
type: concept
title: Agent prompts (procedures)
description: Where LUNA's agent prompts live, how they are copied into a process folder and loaded with front matter stripped, the XML-section convention, how subagent types map to prompt folders, and the known drift between prompt copies.
tags: [prompts, procedures, agents, subagents, configuration]
sources:
  - id: openwiki-source-364a89a77ff1b7418dc1c6c3
    resource: repo://core/agent/base.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-77582883137c489d92067600
    resource: repo://core/agent/tools/_subagents.py
  - id: openwiki-source-277976f7cb0a0aa61d455571
    resource: repo://core/agent/tools/delegation_tools.py
  - id: openwiki-source-8094eb2d8ff4d4977387259c
    resource: repo://core/procedures/agents/default-subagent/agent.md
  - id: openwiki-source-16fc89533f62b78bc2b4b9ac
    resource: repo://core/procedures/main_agent.en.md
  - id: openwiki-source-11ae840fe50156aa29722dff
    resource: repo://core/procedures/main_agent.ru.md
  - id: openwiki-source-26c6b18186bea1910acc990b
    resource: repo://tests/agent/test_bootstrap.py
generated: { by: "codex", at: "2026-12-13T18:45:55.489Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-17T20:29:58.811Z
---

# Agent prompts (procedures)

Procedures hold the persistent instructions that the agent receives before the user’s working context. Their materialized directory is shared by the main agent and its delegated specialists.

## Loading a procedure

On startup, `init_process` refreshes `<root>/procedures` from `core/procedures`. It skips identical files and replaces changed files atomically without copying read-only installation permissions. Bundled prompt edits take effect on restart. load_agent_prompt reads a prompt from the materialized procedures root and strips YAML front matter before it is used as the system prompt.

The main agent always loads main_agent.ru.md, while a subagent of a given type loads agents/<type>/agent.md from the same procedures root. Delegating to a subagent type with no agent.md file raises a DelegationError telling the model to use types listed in its prompt.

## Working with files

The Russian main prompt is organized in XML sections role, environment, tools, delegation, working_method, constraints and response_style, while the English copy lacks the delegation section.

For reading text, including the tail of a log, the prompts direct the agent to use `read` and follow the indicated offset when output is truncated. Shell is for running a program or an explicitly requested command.

The main prompt designates default-subagent as a technical placeholder. It asks the main agent to read the returned artifact, review it, and author the final edit. Delegated instructions must specify what changes are permitted through shell. default-subagent's prompt gives it cold context, notes/artifacts folders and read-only main workspace access through file tools, explicitly explains shell's broader access and asks for a short final summary.

## Shell behavior

Both main prompt copies and the default subagent prompt teach shell actions, task lifecycle, pagination, limits and mode behavior including user task controls in Plan.
