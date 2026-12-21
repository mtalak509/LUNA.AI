# 009. Align the prompt with subagent artifact promotion

- id: 009
- status: building
- source: own
- value: high

## Why

The main prompt still tells the agent to move a subagent artifact into `artifacts/`
using `write`. Reading and rewriting text works, but this cannot copy binary files.

The original append issue is resolved. The prompt no longer requires append-only
updates to `notes/decisions.md`. See [011](011-verified-facts-in-notes.md).

## What changes

Decide whether to limit the prompt to text artifacts or add a binary-safe copy operation
that respects `PathScope`. Keep the prompt and tool descriptions consistent.

## Why this is LUNA

The agent needs to move results between filesystem zones while respecting their access rules.

## Out of scope

- Reading binary formats (card [012](012-non-text-documents.md)).
