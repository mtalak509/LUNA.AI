# 009. Align the prompt with subagent artifact promotion

- id: 009
- status: done
- source: own
- value: high

## Why

The main prompt asked the agent to copy a finished artifact through `write`.
That required the model to reproduce the text and could not preserve arbitrary binary data.

## What changes

The [main agent](../../../core/procedures/main_agent.ru.md) uses `read` to inspect
text at a returned `luna://` address. To save a finished file in the project, it
uses the existing `shell` tool in Act mode with `cp` or PowerShell's
`Copy-Item -LiteralPath`. The original stays in the subagent's zone.

Shell cannot resolve `luna://` addresses. When a copy is needed, the main agent
asks the [subagent](../../../core/procedures/agents/default-subagent/agent.md)
for the absolute path in its summary. It checks the UID and artifact-relative
path against the returned address and stops if it cannot confirm the source.
This check relies on the prompt. Shell runs with host-user access outside `PathScope`.

The prompt also dropped the append-only requirement for `notes/decisions.md`.
See [011](../011-verified-facts-in-notes.md).

## Why this is LUNA

The existing shell copies files without passing their contents through the model.
No dedicated copy or append tool was needed.

## Out of scope

- Reading binary formats ([012](../012-non-text-documents.md)).
- Changing the subagent lifecycle ([033](../033-subagent-lifecycle.md)).
