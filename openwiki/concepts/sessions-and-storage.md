---
type: concept
title: Sessions, process bootstrap and on-disk layout
description: Where LUNA keeps state on disk, how a process and a session are set up, how SessionManager and the AgentSession runner manage turns, and what survives a restart.
tags: [sessions, storage, bootstrap, filesystem, lifecycle]
sources:
  - id: openwiki-source-a87578127072d9fd00cf3737
    resource: repo://cli/app.py
  - id: openwiki-source-7d64ce77652175af9c727d3b
    resource: repo://cli/session.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-0f6198e7506baea3413732f1
    resource: repo://core/agent/catalog.py
  - id: openwiki-source-c1e1fa61ad4e716d4bd46cea
    resource: repo://core/agent/cutover.py
  - id: openwiki-source-dd85edee451d1cd631927428
    resource: repo://core/agent/middleware/context_inject.py
  - id: openwiki-source-3bf9953fbfb047034d201b98
    resource: repo://core/agent/ownership.py
  - id: openwiki-source-07e76361ddee296c51381ff5
    resource: repo://core/agent/session.py
  - id: openwiki-source-27ee44b17a928f4d359d8b25
    resource: repo://core/config.py
  - id: openwiki-source-d517b58e1fe669cb17cf150c
    resource: repo://tests/agent/test_session_manager.py
generated: { by: "codex", at: "2026-12-24T21:42:35.851Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-24T21:42:35.851Z
---

# Sessions, process bootstrap and on-disk layout

A conversation has stable storage and a replaceable workspace binding. Several conversations can use the same project folder with independent attachments and histories.

## Durable records

LUNA uses Path.home() / '.luna' for user state and stores sessions under ~/.luna/sessions. The catalog publishes a versioned session record in a UUID directory after staging succeeds. Rebind updates one record. Deleting a conversation removes its owned storage and leaves external project files in place.

A session without an external project uses its own workspace directory. An external session records a project path separately from its journal, attachments, saved outputs, shell logs and subagent storage. Retiring supported legacy layouts is a separate explicit cutover operation after old writers stop.

### Project guidance across sessions

The workspace owns `LUNA.md`. Two conversations in the same folder share the file but may be using different initial readings. Switching back to an agent still in memory keeps its original guidance. A cold resume reads the file when it builds the agent, and the first turn after a change of project binding uses the new folder. No separate snapshot is written to session storage. Explicit tool reads can appear in the conversation journal.

## Model binding

Each new `session.json` records the original provider, API root, protocol and model ID without the key. A v1 record without that binding opens for viewing only. Use `/reset` to start a conversation with the current default.

## Turn ownership

The CLI binds a new conversation to the canonical launch directory. After initial setup, Save and start creates a session immediately. An ordinary launch or `/reset` waits for a message or attachment before saving a new conversation. Reset preserves prior history and project files.

Process startup installs the HITL registry and copies the shipped procedures to the user home. Each turn builds a fresh agent graph and subagent factory. AgentSession.events is an endless generator over the session queue that does not stop at turn_done, so one consumer can follow many turns.

Session shutdown cancels and awaits its turn, then closes locally owned shell processes. Manager shutdown closes all locally opened sessions, including conversations the CLI previously selected. An interprocess lease keyed by UUID covers admission, confirmations and final persistence. Project rebind and deletion also check background shell ownership; recovery restores a saved terminal outcome when available and otherwise marks the abandoned turn interrupted.
