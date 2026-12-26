---
type: architecture
title: Architecture overview
description: The big picture of LUNA — a thin harness around one self-driving LangChain agent, a flat shared tool pool, filesystem-first state with no database or checkpointer, in-process subagents, and the local CLI.
tags: [architecture, overview, agent, filesystem, langchain]
sources:
  - id: openwiki-source-a87578127072d9fd00cf3737
    resource: repo://cli/app.py
  - id: openwiki-source-7d64ce77652175af9c727d3b
    resource: repo://cli/session.py
  - id: openwiki-source-364a89a77ff1b7418dc1c6c3
    resource: repo://core/agent/base.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-45f514862bd81591fbe0cc62
    resource: repo://core/agent/context_assembler.py
  - id: openwiki-source-8663d578d4a41ad0e6edc1c1
    resource: repo://core/agent/pool.py
  - id: openwiki-source-ef44557fa5de39f25a459d70
    resource: repo://core/agent/shell/models.py
  - id: openwiki-source-b3b30b817c9c2ba06d7f090a
    resource: repo://core/agent/shell/posix_process.py
  - id: openwiki-source-77582883137c489d92067600
    resource: repo://core/agent/tools/_subagents.py
  - id: openwiki-source-277976f7cb0a0aa61d455571
    resource: repo://core/agent/tools/delegation_tools.py
  - id: openwiki-source-6e479670aac673f34064e1c5
    resource: repo://core/agent/tools/shell_tools.py
  - id: openwiki-source-11ae840fe50156aa29722dff
    resource: repo://core/procedures/main_agent.ru.md
  - id: openwiki-source-373836ae53305510d1eb9182
    resource: repo://core/providers/registry.py
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
generated: { by: "codex", at: "2026-12-24T21:42:35.851Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-24T21:42:35.851Z
---

# Architecture overview

LUNA turns a request about files into model calls and tool results. The CLI runs the agent in its own process and locates each saved conversation by its UUID on disk.

## From interface to session

The CLI opens the session catalog under `~/.luna/sessions` and closes its session manager on exit. The REPL opens in the launch directory and drives AgentSession directly. Save and start creates the first session during onboarding. Later prospective conversations become durable on the first message or attachment.

Process startup materializes prompts and initializes the HITL registry. A SessionAgent retains its shell manager between turns and binds the subagent factory for each turn.

For project conventions, the main agent loads the workspace’s [LUNA.md](../project/prompts-and-procedures.md) once when built. Each turn combines that stable guidance with the conversation from disk. Ordinary file tools let the agent maintain the guide under the same permissions as other project documents.

## From turn to tools

Main and delegated agents use LangChain `create_agent` without a checkpointer. Each turn reloads the journal and settings, checks the saved destination and supplies the same resolved model to the graph, delegated agents and summarizer. All agents draw from FULL_POOL, which contains file tools, delegate_to_subagent, two HITL tools and shell.

A subagent is launched from the delegate_to_subagent tool inside the main agent's task and returns a summary plus a list of artifact files from its own zone. Shell uses the session's shared manager and resolves a working directory without PathScope; commands run under the host user's filesystem and network permissions.

## Runtime dependencies

LangChain and LangGraph drive the agent. The OpenAI and Anthropic integrations supply chat models. See the [provider setup guide](../integrations/llm-providers-and-config.md) for endpoint and streaming limits.
