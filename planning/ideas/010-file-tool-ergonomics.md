# 010. Fewer round trips in grep and ls

- id: 010
- status: building
- source: own
- value: medium

## Why

Agents often need the names of matching files or the lines around a match.
A targeted search can answer these questions without a follow-up read.
A detailed directory listing lets the agent compare sizes and modification times.

## What changes

- `grep` accepts a non-negative `context` line count. Merge overlapping windows.
- `files_only` returns each matching path once and requires zero context.
- A positive `max_results` limits matching lines or paths across all files. Context
  lines do not count toward this limit.
- `ls(details=true)` adds file size in bytes and UTC modification time.

Keep existing defaults and [output limits](archive/002-truncate-tool-output.md).

## Why this is LUNA

The tools stay general-purpose. The change makes common chains (`grep` → `read` → `edit`)
shorter.

## Out of scope

- Returning a diff from `edit` would repeat the supplied text in the conversation.
- An undo tool over checkpoints. Rewinding is a user action today and stays one.
- File inputs for `delegate_to_subagent`.
