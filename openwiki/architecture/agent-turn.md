---
type: runtime flow
title: A turn inside BaseAgent
description: How BaseAgent.run_stream runs one turn of the think-act loop — history ownership without a checkpointer, compaction, streaming modes, what gets persisted, and how errors end a turn.
tags: [runtime, agent, streaming, history, langgraph]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-08T18:36:43.944Z
sources:
  - id: openwiki-source-364a89a77ff1b7418dc1c6c3
    resource: repo://core/agent/base.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-07e76361ddee296c51381ff5
    resource: repo://core/agent/session.py
  - id: openwiki-source-4c191222105a52799537e04a
    resource: repo://core/agent/shell/shell_manager.py
generated: { by: "codex", at: "2026-12-08T18:36:43.944Z" }
---

# A turn inside BaseAgent

A turn begins when the CLI or HTTP adapter admits a request for one conversation. The UUID identifies the history to reload and the workspace in which this turn can act.

## Admission and graph construction

AgentSession holds the session's interprocess lease while an asyncio task publishes events to its local queue. A competing submission receives a busy result. The owner records the terminal status before releasing the lease. If replacing the session record fails, it attempts to leave a turn-specific outcome marker for recovery.

SessionAgent reads the current user configuration and builds a fresh main graph for each admitted turn. BaseAgent loads the main conversation from the session journal. Subagents start with an empty message list. The turn context supplies modes, session identity and directory, workspace, agent role, subagent zone and the shell manager.

## History and streaming

run_stream appends the incoming HumanMessage to the working copy and store, runs history compaction before the graph, then streams the whole message list through astream with messages, updates and custom modes and a recursion limit defaulting to 50.

Only messages from updates chunks of the model and tools nodes are persisted, after reasoning blocks are stripped; token chunks from messages mode are streamed but never stored. The final text is taken from the last AIMessage in the working copy. Opening the next turn reconstructs the conversation from its journal.

## Errors and cancellation

A GraphRecursionError becomes an error StreamEvent, a connection error or 404 model-not-found / no-running-instances becomes an error event with code model_unavailable, and any other exception is logged and re-raised. Foreground shell calls stop their task when the awaiting turn is cancelled, while background tasks remain session-owned until explicitly stopped or the session closes.
