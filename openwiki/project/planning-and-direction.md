---
type: project process
title: Planning, digests and design rules
description: Where LUNA's decisions and documentation live — idea cards in planning/, parent-release digests used as scouting material, the changelog, local specs, this wiki — and the standing design rules new work must respect.
tags: [planning, decisions, roadmap, governance, documentation]
sources:
  - id: openwiki-source-364a89a77ff1b7418dc1c6c3
    resource: repo://core/agent/base.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-45f514862bd81591fbe0cc62
    resource: repo://core/agent/context_assembler.py
  - id: openwiki-source-9be528868079f7d782a23170
    resource: repo://planning/ideas/006-general-purpose-subagent.md
  - id: openwiki-source-3594f2d6e5a07ff4e10a4fea
    resource: repo://planning/ideas/029-session-logging.md
  - id: openwiki-source-50a5fefc3885182ec06b8baa
    resource: repo://planning/ideas/034-luna-md.md
  - id: openwiki-source-e432da7dc734f250204cb203
    resource: repo://planning/ideas/archive/index.md
  - id: openwiki-source-1e08ee0705b8be367ac2f608
    resource: repo://planning/index.md
  - id: openwiki-source-a01ee747afcc71ec1338db0e
    resource: repo://planning/README.md
generated: { by: "codex", at: "2026-12-26T12:01:20.211Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-26T12:01:20.211Z
---

# Planning, digests and design rules

The code says how LUNA works today. Why it is built that way, and what gets built next, lives in a
few other places in the repository. This page explains each of them and how they relate.

| Place | What it is | What it is not |
|---|---|---|
| `openwiki/` (this wiki) | how LUNA works today, kept in sync with the code | a plan |
| `planning/` | the decision log: one card per idea, with status | a description of current behaviour |
| `digests/<version>/digest.md` | summaries of releases of the parent project | a backlog |
| `CHANGELOG.md` | what shipped, per release | a plan |
| `specs/<feature>/` | per-feature specs and plans (local, git-ignored) | shared history |

## Origin and independence

LUNA started as a fork of `analyzer-agent-service` and reused its agent core, but it is now an
independent open-source project. Decisions are **not** carried over from the parent by default.
Some code comments still use the parent's vocabulary (references to "V2", principle labels like
"П2", plan section numbers like "15.1"); these are historical markers, not live documents.

## Idea cards (`planning/`)

`planning/README.md` defines the format. Keep each numbered idea in a single English file. The [planning index](../../planning/index.md) tracks cards until they ship. At `done`, move the file to `planning/ideas/archive/` under its original name and move the row to the [archive index](../../planning/ideas/archive/index.md). Update links in the same change.

The archive lists host shell (003), CLI project sessions (007), npm delivery (016) and provider history preparation (030) as done. The main index retains the dropped browser proposal (015).

Card 006 documents why the default subagent still describes itself as a stub and where the English prompt copy has fallen behind the Russian runtime prompt. See [prompts and procedures](prompts-and-procedures.md).

[Card 034](../../planning/ideas/034-luna-md.md) explains why the main agent keeps a stable copy of project guidance. Reusing the same prefix can help a provider reuse cached input. See [using LUNA.md across conversations](../workflows/project-memory.md) for the effects of a later edit.

The [logging proposal](../../planning/ideas/029-session-logging.md) describes a character count after decoding. For current troubleshooting, use the [CLI size warning](../interfaces/cli.md#reading-output), which measures bytes. A non-ASCII character can occupy several UTF-8 bytes.

## Parent-release digests (`digests/`)

Release digests describe what shipped upstream. An idea card can cite its originating digest.
The card records the decision and rationale for LUNA independently of that digest.

## Documentation

This wiki replaced the hand-written `docs/` folder. It is regenerated from the code rather than
edited by hand; how to update it is described in
[development and deployment](../operations/development-and-deployment.md).

## Runtime boundaries

The shipped runtime has these boundaries:

- **Local execution.** The CLI runs the agent in-process and stores session state on disk.
- **No LangGraph checkpointer.** The graph is stateless between turns; LUNA owns the message
  list and its log (see [history and compaction](../architecture/history-and-compaction.md)).
- **No orchestration graph over the agent.** The agent chooses its own route; delegation is a
  tool call (see [architecture overview](../architecture/overview.md)).
- **One flat tool pool, specialization by prompt.** No per-agent tool registries (see
  [tool pool](../tools/tool-pool.md)).
- **General-purpose file tools, no domain schema.** The agent works with the user's files by
  path; there is no privileged document format.
- **Every behavioural feature ships with live scenarios** next to its unit tests (see
  [tests and evals](../testing/tests-and-live-evals.md)).
