---
type: subsystem
title: The flat tool pool and per-agent slices
description: How LUNA defines one shared pool of tools, tags each tool with declarative attributes, computes each agent's slice by subtraction, gates optional subsystems with feature flags, and gives tools access to process services.
tags: [tools, tool-pool, feature-flags, agents, extension]
sources:
  - id: openwiki-source-364a89a77ff1b7418dc1c6c3
    resource: repo://core/agent/base.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-c1be0e08be41c4473bf84742
    resource: repo://core/agent/middleware/permission.py
  - id: openwiki-source-8663d578d4a41ad0e6edc1c1
    resource: repo://core/agent/pool.py
  - id: openwiki-source-e3f88dd0af219ff6f6c2decf
    resource: repo://core/agent/tools/__init__.py
  - id: openwiki-source-23ea0cffc72ce040b46eb998
    resource: repo://core/agent/tools/_hitl.py
  - id: openwiki-source-77582883137c489d92067600
    resource: repo://core/agent/tools/_subagents.py
  - id: openwiki-source-277976f7cb0a0aa61d455571
    resource: repo://core/agent/tools/delegation_tools.py
  - id: openwiki-source-27ee44b17a928f4d359d8b25
    resource: repo://core/config.py
  - id: openwiki-source-11ae840fe50156aa29722dff
    resource: repo://core/procedures/main_agent.ru.md
generated: { by: "codex", at: "2026-12-24T21:42:35.851Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-24T21:42:35.851Z
---

# The flat tool pool and per-agent slices

LUNA starts with a shared collection of tools and subtracts the capabilities unavailable to the current caller. Tool authors register a function once, then use metadata to describe its effects and availability.

## Tool declaration and membership

agent_tool builds a standard LangChain tool and merges is_write, main_only, fs_scope and feature into tool.metadata, supporting bare, parameterized and custom-name forms. The attribute readers return defaults for tools without LUNA metadata.

FULL_POOL contains read, write, edit, ls, find, grep, rm, delegate_to_subagent, ask_user, select_from_options and shell. Only the main agent can use `delegate_to_subagent`.

## Building the active pool

assemble_pool removes tools of disabled features, main_only tools for subagents, tools whose fs_scope is outside the scope's zones, and write tools only when permission_mode is plan. At the start of each turn, `SessionAgent` validates the remaining names in `enabled_tools` and limits both the main pool and the subagent factory to the selected tools. Middleware applies Plan restrictions.

Project memory uses the same file tools as ordinary work. The [main procedure](../project/prompts-and-procedures.md) directs the agent to inspect `LUNA.md` before an update and make a targeted edit. Availability of the file grants no extra tools.

## Dependencies and ownership

Each turn binds its subagent factory through a context variable. The process shares one HITL registry. The shell manager is session-owned infrastructure injected through AgentConfig and each turn's runtime context, and delegation passes the same manager to subagents rather than using a process-global holder.
