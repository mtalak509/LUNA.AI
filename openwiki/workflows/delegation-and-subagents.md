---
type: workflow
title: Delegation to subagents
description: "Delegate a task into a helper directory, inherit turn modes, stream events and receive a summary and artifact addresses."
tags: [delegation, subagents, workflow, streaming, isolation]
sources:
  - id: openwiki-source-364a89a77ff1b7418dc1c6c3
    resource: repo://core/agent/base.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-dd85edee451d1cd631927428
    resource: repo://core/agent/middleware/context_inject.py
  - id: openwiki-source-77582883137c489d92067600
    resource: repo://core/agent/tools/_subagents.py
  - id: openwiki-source-277976f7cb0a0aa61d455571
    resource: repo://core/agent/tools/delegation_tools.py
  - id: openwiki-source-bc779d44eeaa18d27c90f893
    resource: repo://core/agent/tools/fs_paths.py
  - id: openwiki-source-fadeee80ae11640b57e4adbf
    resource: repo://core/procedures/agents/default-subagent/agent.en.md
  - id: openwiki-source-ab74b4a68368843c06ab3eba
    resource: repo://tests/agent/test_shell_integration.py
generated: { by: "codex", at: "2026-12-29T20:17:15.842Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-29T20:17:15.842Z
---

# Delegation to subagents

Delegation starts a helper with its own logical context and writable directory. Give it a concrete task and identify any allowed host-shell changes. The main agent consumes its deliverables through the returned addresses.

## Launching a helper

The main agent and its helpers share the LangChain chat model and history policy selected for the session binding. Each helper keeps its own messages in memory and never appends them to the main journal.

delegate_to_subagent is declared main_only and not a write tool, so subagents cannot delegate and delegation is not gated by Plan or Confirm modes. Before creating a working directory, `delegate_to_subagent` checks for `agents/<type>/agent.en.md` or the legacy `agent.md` and raises `DelegationError` if neither exists.

A new helper gets `notes/`, `artifacts/`, and `.runtime/` under `subagents/<uid>/` inside the explicit session root, plus a namespace `subagent.<type>.<uid6>`. The subagent factory builds a scoped tool pool and passes the workspace, service root, helper directory and shared shell manager explicitly into the new agent.

The helper receives its own procedure without an automatic `LUNA.md` block. Include any project conventions that matter to the delegated task in the instructions you send it.

## Events and result

The subagent inherits the main turn's permission mode, decision mode and session id, and each of its events is forwarded as a subagent_event custom event between namespace_open and namespace_close. Event emission during delegation is best-effort and never fails the delegation.

The result includes the helper’s final text and a sorted list of `luna://subagents/<uid>/artifacts/...` addresses. The main agent can read these files from the session service root, including when the main workspace is external. A subagent exception is caught and returned as a tool result with an error field and empty artifacts, so the main agent's turn continues.

## Shell tasks

A helper's background shell task survives delegation and is accessible to main through the same session manager, while advisor behavior outside file tools is a prompt-level scope instruction.
