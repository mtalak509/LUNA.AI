---
type: interface
title: HTTP server, API and SSE stream
description: The FastAPI agent server — startup, the session-scoped route surface with status codes, the asynchronous turn model over one long-lived Server-Sent Events stream, and how events are normalized for the browser.
tags: [http, api, fastapi, sse, interface]
sources:
  - id: openwiki-source-005cbaacecc681a00b4b1e60
    resource: repo://core/app/routes/_deps.py
  - id: openwiki-source-53e6f36a073f4241bf57b1e0
    resource: repo://core/app/routes/dev.py
  - id: openwiki-source-3f9d7ad731f632978576bec7
    resource: repo://core/app/routes/sessions.py
  - id: openwiki-source-23777f9174e92ec97c2941a7
    resource: repo://core/app/routes/shell.py
  - id: openwiki-source-4a9e014667c5d2fd5ea34178
    resource: repo://core/app/routes/turn.py
  - id: openwiki-source-bfc9e6c28fb445356f8c6a8e
    resource: repo://core/app/routes/workspace.py
  - id: openwiki-source-3a88e4d15da7c9e7b69e7b29
    resource: repo://core/app/server.py
  - id: openwiki-source-5a1154d06cefdb83d986ffbc
    resource: repo://core/app/sse.py
  - id: openwiki-source-6a40b51ef435a5ba146d037c
    resource: repo://core/models.py
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
generated: { by: "codex", at: "2026-12-08T18:36:43.944Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-08T18:36:43.944Z
---

# HTTP server, API and SSE stream

Start `luna-web` to expose the local API. A caller works with a session UUID from creation or discovery. The project path in a request belongs to the server’s filesystem.

## Startup

luna-web runs uvicorn on core.app.server:create_app as a factory with host, port and reload from configuration. create_app configures root_path and CORS, registers sessions, turn, workspace, dev and shell routers, and mounts devfront/static at / only if present.

## Session discovery and workspace binding

`POST /sessions` creates a managed workspace by default or accepts an absolute `project` directory visible to the backend. `GET /sessions` lists saved records. `PATCH /sessions/{id}/workspace` rebinds an external project and returns its new path and revision.

Session filesystem routes look up the durable catalog record before resolving the workspace and service root. An unknown UUID returns 404; history reads can operate without opening a runner.

## Turns and events

`POST /sessions/{id}/turn` starts a background turn and returns 202 with a turn ID, or 409 if the session is busy. An unavailable project or invalid turn configuration returns 422. Events, stop and HITL responses must reach the process owning an active turn; foreign ownership returns 409.

The SSE stream emits one frame per event with namespace, mode and normalized data, and sends a ping comment after 30 seconds without events. SSE normalization converts model chunks to text/reasoning/tool_call_chunks, serializes update messages with message_to_dict, normalizes nested subagent_event payloads, and falls back to the original data if normalization fails.

TurnRequest declares an attachments field that the turn route does not use.

## History, files and shell

Attachment upload and delete return 409 while the session is busy, and WorkspaceManager errors map to 422, 409, 413 and 404.

`fs/tree`, `fs/file`, and `fs/download` resolve public addresses through PathScope. The text viewer returns 413 above 1 MiB and 415 for binary or non-UTF-8 data. Project-relative names and `luna://` resources share this path policy.

Shell endpoints list task snapshots and stop a named task independently of agent modes. Unknown tasks return 404, and an unavailable shell manager returns 503.
