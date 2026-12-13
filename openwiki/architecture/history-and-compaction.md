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
  - id: openwiki-source-3bf9953fbfb047034d201b98
    resource: repo://core/agent/ownership.py
generated: { by: "codex", at: "2026-12-13T16:57:37.236Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-13T17:57:01.149Z
---

# Conversation history and compaction

Conversation history travels with the UUID. Moving a project changes the path used by file tools while keeping the transcript, summaries and large payloads in the same session directory.

## Journal and payloads

MessageStore appends message and summary records to <session>/.runtime/messages.jsonl. Each summary carries the index of the first retained message. MessageStore.load returns all messages when no summary exists, otherwise the last summary followed by message records from its head, and recounts message_count.

load_ui_messages returns raw dicts for the UI and tolerates only a broken last line, raising on a broken line elsewhere. Strings starting with data: and longer than 8192 characters are externalized to .runtime/blobs/<sha1>.b64 and replaced with a blob:<sha1> reference that is not inflated on load.

## Compaction

HistoryCompactor compacts only when the approximate token count reaches 70,000 by default, keeps the last 30 messages, summarizes the head once, writes a summary marker with head computed from message_count, and returns [summary, *tail]. The compaction split moves backwards while the first tail message is a ToolMessage so tool calls and their results are never separated.

Only the main agent gets a HistoryCompactor; it runs in run_stream before the graph, and the production summarizer is one extra chat-model call with a fixed summary prompt.

## Opening an interrupted conversation

After a process dies, the next observer acquires ownership and repairs a partial final record. An unanswered tool call receives an interrupted outcome so the next model request can use the saved exchange without replaying the tool.
