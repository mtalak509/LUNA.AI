---
type: workflow
title: Using LUNA.md across conversations
description: Create a project guide, change a reporting convention and check what survives a declined edit, a resume or a new conversation.
tags: [project-memory, cli, sessions, permissions, compaction]
sources:
  - id: openwiki-source-a87578127072d9fd00cf3737
    resource: repo://cli/app.py
  - id: openwiki-source-0999e357957975c8879ee999
    resource: repo://cli/commands.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-45f514862bd81591fbe0cc62
    resource: repo://core/agent/context_assembler.py
  - id: openwiki-source-dd85edee451d1cd631927428
    resource: repo://core/agent/middleware/context_inject.py
  - id: openwiki-source-3c07a15f2fe640e3fd3b1972
    resource: repo://core/procedures/init_memory.en.md
  - id: openwiki-source-26e0e39b9efec33e7e31fd9a
    resource: repo://core/procedures/init_memory.ru.md
  - id: openwiki-source-16fc89533f62b78bc2b4b9ac
    resource: repo://core/procedures/main_agent.en.md
  - id: openwiki-source-11ae840fe50156aa29722dff
    resource: repo://core/procedures/main_agent.ru.md
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
  - id: openwiki-source-6619c444e5166cf5a5427d6a
    resource: repo://tests/agent/test_context_assembler.py
  - id: openwiki-source-d7a4ab289eaeef09b5be00e3
    resource: repo://tests/evals/luna_md/.dataset.json
  - id: openwiki-source-98274caf15f69dd27aa9bb30
    resource: repo://tests/evals/test_luna_md_driver.py
generated: { by: "codex", at: "2026-12-29T20:39:14.192Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-29T20:39:14.192Z
---

# Using LUNA.md across conversations

Use `LUNA.md` for conventions you would otherwise repeat each time you open a project. For a monthly report, that might mean the units for revenue, the location of the template and the meaning of a team abbreviation. The guide is a Markdown file in the project root. Anyone editing it can change the defaults a fresh conversation sees.

**Keep secrets out of the guide.** The main agent includes up to 32 KiB of its contents in requests to the configured model provider. Text in the guide cannot grant permissions or switch execution modes.

## Start a guide

Launch `luna` in the project directory. To preview what LUNA would write, enter each of these commands on its own line.

```text
/plan
/init
```

If the file is missing, the agent can inspect selected project files and suggest a short guide based on what it finds. In an empty project the starting content is just `# LUNA.md` with a trailing newline. To request a write and review the proposed contents, run the following commands.

```text
/act
/confirm
/init
```

Review the write before approving it. Each `/init` starts an ordinary agent turn. An existing guide, even an empty one, should be left alone. To change that guide, ask for the specific edit.

Before creating `LUNA.md`, the prompt asks the agent to confirm that it is absent with a successful `find(pattern="LUNA.md")` or a complete root listing from `ls`. A failed `read` alone gives insufficient evidence.

## Change a reporting convention

If you already know the rule, you can skip initialization. With writes enabled, ask LUNA to remember just that fact.

> Remember for this project that revenue in monthly reports is expressed in thousands of rubles.

Check the proposed change to `LUNA.md`. Once the file exists, the agent may also propose targeted changes as you clarify lasting preferences. The [main prompt](../project/prompts-and-procedures.md#project-guidance-in-lunamd) directs it to read the current file and preserve unrelated entries.

For a one-off exception, say “Use millions of rubles for the May report only.” The next report should use thousands again. To change the default, say “From now on, report revenue in millions of rubles. Replace the previous rule in the project guide.”

| Decision on the replacement | Continue or resume this conversation | Start a fresh conversation |
|---|---|---|
| Approve and the edit succeeds | Use millions. If the loaded guidance still says thousands, check the current file on each affected request. | Use the saved rule in millions. |
| Decline the edit | Use millions until you change the instruction, even after history compaction. The agent should wait for new permission before retrying the write. | Use the original rule in thousands. |

This example assumes no further edits. Use `/sessions` to reopen saved history or `/reset` to start a fresh conversation in the project. The [memory scenarios](../testing/tests-and-live-evals.md#project-memory-across-turns) exercise both paths.

## Check an unexpected result

1. **Check the file.** Ask LUNA to read the root `LUNA.md` and quote the relevant line. A preference can still be present in the conversation after you decline a save.
2. **Check which conversation is active.** The agent takes a snapshot when it is built. If you edited the file yourself, start a fresh conversation to pick up the change. A summary can carry an earlier agreement forward when you resume saved history.
3. **Check the [CLI warning](../interfaces/cli.md#reading-output).** A guide above 8 KiB can still fit in full. Above 32 KiB, later rules may be missing. Shorten the guide and keep the most important conventions near the top.

To retire a rule, ask LUNA to forget that entry and check the proposed edit. A successful edit removes it from the guide. Earlier messages and the active context can still contain the old text. See [conversation history and compaction](../architecture/history-and-compaction.md) for how LUNA retains history.
