---
type: interface
title: CLI REPL
description: "Run the CLI in a project directory, save or reopen conversations, manage modes, attach files and read history."
tags: [cli, repl, interface, prompt-toolkit, rich]
sources:
  - id: openwiki-source-a87578127072d9fd00cf3737
    resource: repo://cli/app.py
  - id: openwiki-source-89d8131964331b4892ee1631
    resource: repo://cli/banner.py
  - id: openwiki-source-0999e357957975c8879ee999
    resource: repo://cli/commands.py
  - id: openwiki-source-c46570de609dc2e9a293d8a2
    resource: repo://cli/config.py
  - id: openwiki-source-aad86d36958043a967b24d2e
    resource: repo://cli/history.py
  - id: openwiki-source-c51e1c6f2d4bcb4d55b3ef1a
    resource: repo://cli/hitl.py
  - id: openwiki-source-924f44a9e3cc25a8e6d13bcb
    resource: repo://cli/prompt.py
  - id: openwiki-source-44dfdee2d2532b93ba639c86
    resource: repo://cli/render.py
  - id: openwiki-source-7d64ce77652175af9c727d3b
    resource: repo://cli/session.py
  - id: openwiki-source-5b57ef5e189991710fc2438c
    resource: repo://cli/setup/flow.py
  - id: openwiki-source-f2e780a6899504a6a25fdf90
    resource: repo://cli/turn.py
  - id: openwiki-source-aa18c3e4f9463694e94bb3b2
    resource: repo://cli/updates.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-45f514862bd81591fbe0cc62
    resource: repo://core/agent/context_assembler.py
  - id: openwiki-source-26e0e39b9efec33e7e31fd9a
    resource: repo://core/procedures/init_memory.ru.md
  - id: openwiki-source-6c600fa20c0ea362c2739db3
    resource: repo://tests/cli/test_display.py
  - id: openwiki-source-079b7b5ed17b85aa1fc87772
    resource: repo://tests/cli/test_session_lifecycle.py
  - id: openwiki-source-5ecac3b6e4007e4dfce2ac20
    resource: repo://tests/cli/test_setup_flow.py
  - id: openwiki-source-3c2908565fce6eea1dea5dfa
    resource: repo://tests/cli/test_turn.py
generated: { by: "codex", at: "2026-12-26T12:01:20.211Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-26T12:01:20.211Z
---

# CLI REPL

Run `luna` or `python -m cli` in the project directory. The CLI drives the agent in-process. A saved conversation has a UUID and can later be reopened with `/sessions`.

## Starting and resuming

On startup LUNA waits up to one second for GitHub's latest stable release. When a newer version exists, the banner shows the npm command and the release download link. A failed check leaves the prompt unchanged.

On first interactive launch, choose **Get started** and follow the [provider setup guide](../integrations/llm-providers-and-config.md). Run `luna setup` from the terminal or use `/setup` inside the REPL to change the default for future conversations. With redirected input the CLI skips the wizard. `/help` and `/quit` work without credentials.

The CLI logs to `~/.luna/cli/repl.log`, handles most slash commands locally, and closes its session manager on exit. Save and start creates the first conversation immediately. On later launches the CLI waits for a prompt or successful attachment before persisting a new conversation in the launch directory.

`/sessions` lists conversations for the current project. `/sessions --all` spans projects, and either form accepts a UUID. Selecting a row restores saved modes and prints the conversation history. LUNA displays the current turn status, the latest summary when present, and the remaining messages with tool calls and results.

An unavailable project can still have readable history. `/rebind [directory]` displays the old and new paths and asks for confirmation before updating the binding.

## Commands

`/init` takes no arguments. It sends a bundled instruction through the ordinary turn flow, so the model checks the workspace and uses the current permissions. An existing `LUNA.md`, even an empty one, should be left alone. In Plan you can review a draft. In Act with Confirm you can approve or decline the write. To save just one convention, ask LUNA to remember it directly. See [using LUNA.md across conversations](../workflows/project-memory.md).

`/fs [path]` lists accessible files, `/attach <path> [--overwrite]` copies a file to `luna://attachments/`, and `/reset` leaves the saved conversation intact and starts a fresh one. `/plan`, `/act`, `/confirm`, and `/accept` select the execution modes. `/shell tasks` lists shell tasks and `/shell stop <id>` stops one in the selected session, including in Plan mode. In full mode shell result rendering puts metadata before the output preview.

## Driving a turn

drive_turn starts the turn on the AgentSession runner, drains events until turn_done, intercepts HITL events to ask the user and resolve them while the turn is parked, and on its own failure cancels the turn and drains leftover events. During a turn, Esc or Ctrl+C cancels the turn. The listener pauses for interactive questions and stays off when input or output is redirected.

CLI confirm prompts offer yes, yes-and-stop-asking and no; the middle option switches the CLI state and the live session to accept_all, and select answers are returned as selected id or free_text value. HITL extraction in the CLI unwraps exactly one level of subagent_event so subagent questions are answered the same way.

## Reading output

The first turn can show a project memory warning. For example, `LUNA.md: loaded 16384 of 32768 bytes. Warning threshold: 8192.` means the entire 16 KiB guide reached the agent. A size warning starts above 8 KiB. If the guide exceeds 32 KiB, a truncation warning takes its place. Move important rules to the top or shorten the file before opening a fresh conversation.

If LUNA cannot read or decode the guide, it warns you and continues without that content. A missing guide is normal. Loading the guide leaves the file unchanged.

A blank line separates each interactive prompt from the preceding output.

Use `/display` to choose the detail level for subsequent turns. `/display compact` shows each tool name and its key arguments on one line, shortened to fit the terminal. Subagent boundaries and failures stay visible. `/display full` adds bounded argument and result previews. Both keep approval prompts visible. The choice persists across projects in `~/.luna/cli/setting.toml`. A missing or invalid setting defaults to compact.

In full mode an edit shows a coloured unified diff capped at 40 lines. The CLI renderer separates answer output from tool output with a single blank line printed only when the turn switches between the two block kinds, and cuts long tool results with a pluralized '… N more lines' note.

The CLI's confirm, select and prompt texts are in English, offering Yes, Yes and don't ask again, No for confirmations and Your own answer for free text.
