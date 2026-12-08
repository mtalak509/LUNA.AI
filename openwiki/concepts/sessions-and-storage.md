---
type: concept
title: Sessions, process bootstrap and on-disk layout
description: Where LUNA keeps state on disk, how a process and a session are set up, how SessionManager and the AgentSession runner manage turns, and what survives a restart.
tags: [sessions, storage, bootstrap, filesystem, lifecycle]
sources:
  - id: openwiki-source-7d64ce77652175af9c727d3b
    resource: repo://cli/session.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-0f6198e7506baea3413732f1
    resource: repo://core/agent/catalog.py
  - id: openwiki-source-c1e1fa61ad4e716d4bd46cea
    resource: repo://core/agent/cutover.py
  - id: openwiki-source-3bf9953fbfb047034d201b98
    resource: repo://core/agent/ownership.py
  - id: openwiki-source-07e76361ddee296c51381ff5
    resource: repo://core/agent/session.py
  - id: openwiki-source-bc779d44eeaa18d27c90f893
    resource: repo://core/agent/tools/fs_paths.py
  - id: openwiki-source-3a88e4d15da7c9e7b69e7b29
    resource: repo://core/app/server.py
  - id: openwiki-source-27ee44b17a928f4d359d8b25
    resource: repo://core/config.py
generated: { by: "codex", at: "2026-12-08T18:36:43.944Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-08T18:36:43.944Z
---

# Sessions, process bootstrap and on-disk layout

A conversation has stable storage and a replaceable workspace binding. This lets a browser inspect history while the project is offline, and lets several conversations use the same folder with independent attachments and histories.

## Durable records

LUNA's on-disk home is a fixed ~/.luna resolved with Path.home(), not configurable via environment, with the HTTP server's session root at ~/.luna/sessions. The catalog publishes a versioned session record in a UUID directory after staging succeeds. Rebind updates one record. Deleting a conversation removes its owned storage and leaves external project files in place.

A managed web chat uses <session>/workspace. An external session records a project path separately from its journal, attachments, saved outputs, shell logs and subagent storage. Server startup discovers saved sessions through the catalog. Retiring supported legacy layouts is a separate explicit cutover operation after old writers stop.

## Adapters and turn ownership

CLI and HTTP use the same catalog and UUIDs. The CLI binds a new conversation to the canonical launch directory. A fresh CLI launch stays transient until its first turn or attachment. /reset starts another conversation and preserves the old history and project files.

Process startup installs the HITL registry and copies the shipped procedures to the user home. Agent graphs, clients and delegation configuration are assembled for each turn. AgentSession.events is an endless generator over the session queue that does not stop at turn_done, so one consumer can follow many turns.

Session shutdown cancels and awaits its turn, then closes locally owned shell processes. Manager shutdown closes all locally opened sessions, including conversations the CLI previously selected. An interprocess lease keyed by UUID covers admission, confirmations and final persistence. Project rebind and deletion also check background shell ownership; recovery restores a saved terminal outcome when available and otherwise marks the abandoned turn interrupted.
