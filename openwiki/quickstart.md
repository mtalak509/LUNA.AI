---
type: quickstart
title: LUNA quickstart and task map
description: What LUNA is, how to run it, and a routing map from common development tasks to the wiki pages and source files that own them.
tags: [quickstart, overview, navigation, onboarding]
sources:
  - id: openwiki-source-a87578127072d9fd00cf3737
    resource: repo://cli/app.py
  - id: openwiki-source-0999e357957975c8879ee999
    resource: repo://cli/commands.py
  - id: openwiki-source-7d64ce77652175af9c727d3b
    resource: repo://cli/session.py
  - id: openwiki-source-364a89a77ff1b7418dc1c6c3
    resource: repo://core/agent/base.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-0f6198e7506baea3413732f1
    resource: repo://core/agent/catalog.py
  - id: openwiki-source-45f514862bd81591fbe0cc62
    resource: repo://core/agent/context_assembler.py
  - id: openwiki-source-a3f7172dfb05f5eaf3572b52
    resource: repo://core/agent/procedures.py
  - id: openwiki-source-ef44557fa5de39f25a459d70
    resource: repo://core/agent/shell/models.py
  - id: openwiki-source-277976f7cb0a0aa61d455571
    resource: repo://core/agent/tools/delegation_tools.py
  - id: openwiki-source-e1f3d5a721b9517f9aa6ba09
    resource: repo://core/agent/tools/files_tools.py
  - id: openwiki-source-6e479670aac673f34064e1c5
    resource: repo://core/agent/tools/shell_tools.py
  - id: openwiki-source-3c07a15f2fe640e3fd3b1972
    resource: repo://core/procedures/init_memory.en.md
  - id: openwiki-source-26e0e39b9efec33e7e31fd9a
    resource: repo://core/procedures/init_memory.ru.md
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
  - id: openwiki-source-c25ca2d26e2574407930474f
    resource: repo://scripts/pack_npm.py
  - id: openwiki-source-d517b58e1fe669cb17cf150c
    resource: repo://tests/agent/test_session_manager.py
generated: { by: "codex", at: "2026-12-29T20:17:15.842Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-29T20:35:30.319Z
---

# LUNA quickstart and task map

**LUNA** is a personal work assistant for reading and editing documents and files. You ask in
plain language; one LLM agent does the work by calling general-purpose file tools and host
shell commands. It is a thin
harness around a LangChain v1 `create_agent` loop: no workflow engine, no database, no LangGraph
checkpointer. Project files stay in their working directory. Session history and service files live under `~/.luna/sessions/`.

Start with the [architecture overview](architecture/overview.md).

## Run it

On Linux x64 or Windows x64, install the CLI with Node.js and npm. Run these commands from the directory where you want to work.

```sh
npm install -g luna-core
luna
```

You can also [download a standalone archive](https://github.com/mtalak509/LUNA.AI/releases/latest) and extract the entire directory. Both installation methods include Python. For development, [run from source](../README.md#run-from-source) with Python 3.11.

On the first interactive launch, choose a provider and a model in the setup wizard. Run `luna setup` from a terminal or `/setup` inside LUNA to change the default for new conversations. Saved conversations keep their model. See
[development and deployment](operations/development-and-deployment.md) and
[LLM providers and configuration](integrations/llm-providers-and-config.md).

## Task map

| I want to… | Read | Main code |
|---|---|---|
| understand the whole system | [architecture overview](architecture/overview.md) | `core/agent/base.py`, `core/agent/bootstrap.py` |
| follow one turn / debug a turn that fails | [a turn inside BaseAgent](architecture/agent-turn.md) | `BaseAgent.run_stream`, `AgentSession` |
| change Plan/Act, Confirm, or the injected context | [middleware](architecture/middleware.md) | `core/agent/middleware/` |
| change how history is stored or compacted | [history and compaction](architecture/history-and-compaction.md) | `core/agent/messages.py`, `compaction.py` |
| add or change a tool | [tool pool](tools/tool-pool.md), [file tools](tools/file-tools.md) | `core/agent/tools/`, `core/agent/pool.py` |
| run commands, manage background work or debug cleanup | [host shell](tools/host-shell.md) | `core/agent/shell/`, `core/agent/tools/shell_tools.py` |
| change what an agent may read or write | [zones and PathScope](concepts/zones-and-path-scope.md) | `core/agent/tools/fs_paths.py` |
| change attachments / user uploads | [zones and PathScope](concepts/zones-and-path-scope.md) | `core/agent/workspace.py` |
| change session layout or startup | [sessions and storage](concepts/sessions-and-storage.md) | `core/agent/session.py`, `bootstrap.py`, `core/config.py` |
| add or change a subagent | [delegation](workflows/delegation-and-subagents.md), [prompts](project/prompts-and-procedures.md) | `delegation_tools.py`, `core/procedures/agents/` |
| change agent questions / confirmations | [modes and HITL](workflows/modes-and-hitl.md) | `core/agent/tools/_hitl.py`, `hitl_tools.py` |
| create or change a project guide with `/init` and follow-up requests | [using LUNA.md across conversations](workflows/project-memory.md) | `core/procedures/init_memory.en.md` |
| understand when an edited guide takes effect | [project guidance](project/prompts-and-procedures.md#project-guidance-in-lunamd) | `core/agent/context_assembler.py`, `core/agent/middleware/context_inject.py` |
| diagnose a memory regression after resume or compaction | [memory scenarios](testing/tests-and-live-evals.md#project-memory-across-turns) | `tests/evals/luna_md/` |
| edit the agent's instructions | [prompts and procedures](project/prompts-and-procedures.md) | `core/procedures/main_agent.en.md` |
| touch the CLI | [CLI](interfaces/cli.md) | `cli/` |
| configure a provider and default model | [LLM providers](integrations/llm-providers-and-config.md) | `cli/setup/flow.py`, `core/providers/registry.py` |
| write tests or a live scenario | [tests and evals](testing/tests-and-live-evals.md) | `tests/`, `tests/evals/` |
| propose a new feature | [planning and design rules](project/planning-and-direction.md) | `planning/` |
| update this documentation | [development and deployment](operations/development-and-deployment.md#documentation) | `openwiki/INSTRUCTIONS.md`, `.openwikiignore` |
| publish npm packages or retry a partial release | [release and publication](operations/development-and-deployment.md#release-and-publication) | `.github/workflows/publish-npm.yml`, `scripts/publish_npm.sh` |
| verify a wheel or prepare a release | [development and deployment](operations/development-and-deployment.md) | `tests/test_core_wheel.py`, `pyproject.toml` |

## Working in a project

Start `luna` in the directory you want to work on. First-run setup creates a session when you select **Save and start**. On later launches, the first prompt or successful attachment saves the conversation. Use `/sessions` to reopen a conversation for this project or `/sessions --all` to search across directories. History survives restarts. Use `/rebind` to confirm the new location after moving a project.

Use `luna://attachments/<name>` to read an uploaded input. A plain path with the same filename means a project file. Shell commands run with host-user access and share a task manager within the session. Plan blocks agent shell calls, but direct task controls remain available.

Use `/init` to ask LUNA to create a short [project guide](workflows/project-memory.md) in the project root. Start in `/plan` to preview it. To review the actual write, enter `/act`, then `/confirm`, then `/init`. If `LUNA.md` already exists, ask for a specific change. If you only need one preference, ask LUNA to remember it. For example, “Remember that our monthly reports use thousands of rubles.” A fresh conversation loads the saved guide. The current agent keeps its original starting context and can check the file when needed.

Keep secrets out of `LUNA.md`. The configured model provider receives up to 32 KiB of the guide in the main agent’s requests.

The main prompt is `main_agent.en.md`. CLI menus and shell metadata are in English.

## Conventions in one breath

Python 3.11, line length 100, ruff + black + mypy (`disallow_untyped_defs`). English code
comments only where they clarify. No database, no checkpointer, no orchestration graph. Every
behaviour change ships with unit tests and a live DeepEval scenario. Conventional Commits in
English; releases are manual.
