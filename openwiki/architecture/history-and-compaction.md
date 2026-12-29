---
type: subsystem
title: Conversation history and compaction
description: How the main agent's conversation is kept as an append-only messages.jsonl log with summary markers, and how HistoryCompactor shrinks long histories once without orphaning tool results.
tags: [history, compaction, persistence, messages, runtime]
sources:
  - id: openwiki-source-364a89a77ff1b7418dc1c6c3
    resource: repo://core/agent/base.py
  - id: openwiki-source-6c1dca47c3baeab5649535ab
    resource: repo://core/agent/compaction.py
  - id: openwiki-source-30add05b9a24cb76dcc6329a
    resource: repo://core/agent/messages.py
  - id: openwiki-source-dd85edee451d1cd631927428
    resource: repo://core/agent/middleware/context_inject.py
  - id: openwiki-source-3bf9953fbfb047034d201b98
    resource: repo://core/agent/ownership.py
  - id: openwiki-source-11ae840fe50156aa29722dff
    resource: repo://core/procedures/main_agent.ru.md
  - id: openwiki-source-18777cbed54af6ca4d40bc05
    resource: repo://core/procedures/summary.en.md
  - id: openwiki-source-d7a4ab289eaeef09b5be00e3
    resource: repo://tests/evals/luna_md/.dataset.json
  - id: openwiki-source-063787efea44cc77f5a3ef2f
    resource: repo://tests/evals/luna_md/test_luna_md.py
generated: { by: "codex", at: "2026-12-26T12:01:20.211Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-29T20:17:15.842Z
---

# Conversation history and compaction

Conversation history travels with the UUID. Moving a project changes the path used by file tools while keeping the transcript, summaries and large payloads in the same session directory.

## Journal and payloads

MessageStore appends message and summary records to <session>/.runtime/messages.jsonl. Each summary carries the index of the first retained message. MessageStore.load returns all messages when no summary exists, otherwise the last summary followed by message records from its head, and recounts message_count.

load_ui_messages returns raw dicts for the UI and tolerates only a broken last line, raising on a broken line elsewhere. Strings starting with data: and longer than 8192 characters are externalized to .runtime/blobs/<sha1>.b64 and replaced with a blob:<sha1> reference that is not inflated on load.

## Compaction

HistoryCompactor compacts only when the approximate token count reaches 70,000 by default, keeps the last 30 messages, summarizes the head once, writes a summary marker with head computed from message_count, and returns [summary, *tail]. The compaction split moves backwards while the first tail message is a ToolMessage so tool calls and their results are never separated.

Only the main agent compacts history before running the graph. The summarizer sends one extra request with a fixed prompt to the model already resolved for the turn.

The automatic `LUNA.md` prefix stays outside this journal and the summarizer input. A tool result or user request can still quote the file. The summary prompt asks the model to carry forward the latest agreement, its scope, the rule it replaced, temporary exceptions and the outcome of any save. A past save cannot establish what is on disk today. For example, a user can ask for revenue in millions, then decline the edit to the project guide. The [standing preference](../workflows/project-memory.md) still applies after compaction in that conversation. A fresh conversation can only pick up the saved rule.

The [memory regression](../testing/tests-and-live-evals.md#project-memory-across-turns) exercises a successful edit through two compactions. Each summary has to convey the new standing rule and the successful save. A correct report alone cannot demonstrate this because the agent can recover the units by reading the file.

## Opening an interrupted conversation

After a process dies, the next observer acquires ownership and repairs a partial final record. An unanswered tool call receives an interrupted outcome so the next model request can use the saved exchange without replaying the tool.
