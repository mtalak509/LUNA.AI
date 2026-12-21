# 015. Build the luna-web browser client

- id: 015
- status: dropped
- source: own
- value: high

## Decision

Core runs directly in the terminal. The browser client and HTTP server are outside its scope.

## Original proposal

The previous browser client is unavailable. Users need a browser interface for the
local FastAPI server and the conversations they start in the CLI.

## What changes

Build and version the client served by `luna-web`. Use the session API defined in
[007](archive/007-cli-any-directory.md) for chat, streamed turns, confirmations, attachments
and workspace browsing. Show saved history and distinguish busy, interrupted and
missing-project states. Let users confirm a new project binding before applying it.

Verify in a browser that a user can reopen a CLI conversation, see a completed turn,
and continue it. Check that the client loads from a clean checkout and ships with
the supported web distribution, including the Docker image.

## Why this is LUNA

The browser and CLI share the same filesystem-backed sessions and agent runtime.

## Out of scope

The session catalog, turn ownership and HTTP/SSE contracts belong to 007.
