---
type: architecture
title: Architecture overview
description: The big picture of LUNA — a thin harness around one self-driving LangChain agent, a flat shared tool pool, filesystem-first state with no database or checkpointer, in-process subagents, and two front ends over one core.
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
  - id: openwiki-source-0f6198e7506baea3413732f1
    resource: repo://core/agent/catalog.py
  - id: openwiki-source-8663d578d4a41ad0e6edc1c1
    resource: repo://core/agent/pool.py
  - id: openwiki-source-ef44557fa5de39f25a459d70
    resource: repo://core/agent/shell/models.py
  - id: openwiki-source-b3b30b817c9c2ba06d7f090a
    resource: repo://core/agent/shell/posix_process.py
  - id: openwiki-source-277976f7cb0a0aa61d455571
    resource: repo://core/agent/tools/delegation_tools.py
  - id: openwiki-source-6e479670aac673f34064e1c5
    resource: repo://core/agent/tools/shell_tools.py
  - id: openwiki-source-3a88e4d15da7c9e7b69e7b29
    resource: repo://core/app/server.py
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
generated: { by: "codex", at: "2026-12-08T16:01:42.415Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-08T16:01:42.415Z
---

# Architecture overview

LUNA turns a request about files into model calls and tool results. The CLI runs the core in its own process. FastAPI exposes the same core to local HTTP clients. Both locate a conversation by its UUID on disk.

## From interface to session

The HTTP server opens the filesystem catalog under the user home and closes its process-owned sessions at shutdown. Restarting the server preserves saved conversations. The REPL starts in the exact launch directory and drives AgentSession directly. A new selection becomes durable on its first message or attachment.

Process startup materializes prompts and initializes the HITL registry. A SessionAgent retains its shell manager between turns and binds tool clients and the subagent factory while executing each turn.

## From turn to tools

The main turn and delegated tasks use BaseAgent with a LangChain create_agent graph and no graph checkpointer. The main graph is assembled at each turn so it sees the latest settings and journal. All agents draw tools from one flat FULL_POOL list containing file tools, RAG tools, delegate_to_subagent, the two HITL tools and shell.

A subagent is launched from the delegate_to_subagent tool inside the main agent's task and returns a summary plus a list of artifact files from its own zone. Shell uses the session's shared manager and resolves a working directory without PathScope; commands run under the host user's filesystem and network permissions.

## Runtime dependencies

The project dependencies include langchain, langchain-openai and langgraph but no LangGraph checkpoint package.
