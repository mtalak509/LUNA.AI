# 029. Organize session logs and add developer mode

- id: 029
- status: shaped
- source: own
- value: high

## Why

After several rejected shell calls, the agent answered once and then failed on
two successive turns. The conversation journal showed the tool errors, but the
shared CLI log recorded only a generic failure for each later turn. Without the
original exception, we could not tell whether the failures were related.

## What changes

- Review what belongs in the process log, session diagnostics and conversation
  journal. Keep diagnostic events out of the history sent to the model.
- Write each session's technical logs inside its own session directory. Keep
  startup failures diagnosable before a session exists.
- At each `SessionAgent` initialization, log `project_memory_chars` once in
  session diagnostics, including in normal mode. Count the characters in
  the [project memory](034-luna-md.md) blocks returned by `ContextAssembler`
  after decoding and any truncation, before XML escaping and wrapping.
  Record `0` if no memory was loaded. Keep the memory text out of the log.
- Define consistent timestamps, severity levels, event names and identifiers
  so a developer can follow a turn across model requests and tool calls.
- Add an opt-in developer mode that preserves the original exception type,
  sanitized cause and traceback while keeping normal CLI errors concise.
- Decide how logs rotate and expire. Check that credentials, authorization
  headers and raw provider payloads stay out of logs in both modes.

## Why this is LUNA

Opening one local session directory should be enough to investigate a failed
turn without searching through unrelated conversations or running a log server.

## Out of scope

Remote telemetry, changes to shell argument validation and fixes for specific
provider failures.
