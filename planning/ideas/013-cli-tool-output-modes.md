# 013. Choose how much tool activity the CLI shows

- id: 013
- status: accepted
- source: own
- value: high

## Why

Follow the agent without filling the scrollback with tool output. Switch to
bounded previews when inspecting a particular turn.

## What changes

Use `/display` to choose a mode or enter `/display compact` or `/display full`.
Apply the choice to subsequent turns across projects. Save `display_mode` in
`~/.luna/cli/setting.toml`. A missing or invalid preference defaults to compact.

- Compact shows one line per call with key arguments and subagent boundaries. Hide file contents,
  successful results and edit previews.
- Full keeps the previous argument, result and diff previews with their existing
  limits. Respect upstream masking and [output limits](archive/002-truncate-tool-output.md).
- Both modes show failures, answers, user questions and permission requests.
  Treat tool data as literal text. Keep existing scrollback.

## Why this is LUNA

The CLI renders the same stream in either mode. Neither the model context nor
the tools, permission checks or saved sessions depend on the display policy.

## Out of scope

Startup flags, an off mode, unbounded dumps, per-tool settings and replay.
