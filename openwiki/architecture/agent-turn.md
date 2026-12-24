---
type: runtime flow
title: A turn inside BaseAgent
description: How BaseAgent.run_stream runs one turn of the think-act loop — history ownership without a checkpointer, compaction, streaming modes, what gets persisted, and how errors end a turn.
tags: [runtime, agent, streaming, history, langgraph]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-24T21:42:35.851Z
sources:
  - id: openwiki-source-364a89a77ff1b7418dc1c6c3
    resource: repo://core/agent/base.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-07e76361ddee296c51381ff5
    resource: repo://core/agent/session.py
  - id: openwiki-source-4c191222105a52799537e04a
    resource: repo://core/agent/shell/shell_manager.py
  - id: openwiki-source-77582883137c489d92067600
    resource: repo://core/agent/tools/_subagents.py
  - id: openwiki-source-c6e73c96bf106d86f36b6e6a
    resource: repo://core/providers/base.py
  - id: openwiki-source-b89da5e55e19fbb2f897bff7
    resource: repo://core/providers/history.py
generated: { by: "codex", at: "2026-12-24T21:42:35.851Z" }
---

# A turn inside BaseAgent

A turn begins when the CLI admits a request for one conversation. The UUID identifies the history to reload and the workspace in which this turn can act.

## Admission and graph construction

AgentSession holds the session's interprocess lease while an asyncio task publishes events to its local queue. A competing submission receives a busy result. The owner records the terminal status before releasing the lease. If replacing the session record fails, it attempts to leave a turn-specific outcome marker for recovery.

SessionAgent checks the saved provider, endpoint and protocol before building a model for the session’s original ID. The main graph, delegated agents and summarizer share that turn’s model. BaseAgent loads the main conversation from the journal. Subagents start with an empty history. The turn context supplies modes, session identity and directory, workspace, agent role, subagent zone and the shell manager.

The graph is new on every turn, but the session agent reuses its assembled system instructions and [project guidance](../project/prompts-and-procedures.md). Its first stream drains any memory warnings as separate CLI events before running the graph.

## History and streaming

Bootstrap passes the bound provider’s history policy to the main agent and its subagents. The policy prepares completed updates for storage and prepares the working copy for the next request.

run_stream appends the incoming HumanMessage to the working copy and store, runs history compaction before the graph, then streams the whole message list through astream with messages, updates and custom modes and a recursion limit defaulting to 50.

Only messages from updates chunks of the model and tools nodes are persisted, after reasoning blocks are stripped; token chunks from messages mode are streamed but never stored. The final text is taken from the last AIMessage in the working copy. Opening the next turn reconstructs the conversation from its journal.

On the Responses API, replay removes item IDs from text blocks and linked function calls. The journal keeps those IDs. The working copy preserves the message ID and tool call ID so results still match their calls. Other protocols replay the stored messages unchanged.

## Errors and cancellation

Graph recursion limits produce an error event. An OpenAI connection failure or HTTP 404 yields `model_unavailable`. Other unexpected graph failures surface as a generic runtime error to avoid exposing provider details. Foreground shell calls stop their task when the awaiting turn is cancelled, while background tasks remain session-owned until explicitly stopped or the session closes.
