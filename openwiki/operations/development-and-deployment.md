---
type: operations
title: Development setup, tooling and deployment
description: How to install and run LUNA for development, the lint/format/type-check and test settings, the Docker image and its current caveats, helper scripts, and repository documentation.
tags: [operations, development, docker, tooling, release]
sources:
  - id: openwiki-source-ea70eb6c045047448e446296
    resource: repo://.gitignore
  - id: openwiki-source-e119253b3c3737247dc63f2a
    resource: repo://.openwikiignore
  - id: openwiki-source-ca6cb4b1a14fd7969dfae3ec
    resource: repo://CHANGELOG.md
  - id: openwiki-source-89d8131964331b4892ee1631
    resource: repo://cli/banner.py
  - id: openwiki-source-b3b30b817c9c2ba06d7f090a
    resource: repo://core/agent/shell/posix_process.py
  - id: openwiki-source-b7a3fbd681395fd1518b26c1
    resource: repo://core/agent/shell/windows_process.py
  - id: openwiki-source-5be27729131e30130689f927
    resource: repo://docker/docker-compose.yml
  - id: openwiki-source-7f1ca00753e95588bc8efa39
    resource: repo://docker/Dockerfile
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
generated: { by: "codex", at: "2026-12-08T15:59:57.425Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-08T15:59:57.425Z
---

# Development setup, tooling and deployment

## Environment

LUNA requires **Python 3.11 exactly** (`requires-python = ">=3.11,<3.12"`). The development
environment is Windows-first (PowerShell), so watch for file-handle locks (an open log file blocks
`shutil.rmtree`) and CRLF/LF differences; tests that compare files normalize line endings for
that reason.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .[dev]          # + pytest, pytest-asyncio, respx, ruff, black, mypy
pip install -e .[dev,eval]     # + DeepEval for live scenarios
copy .env.example .env         # fill in the LLM endpoint
```

On Linux, create the environment with `python3.11 -m venv .venv`, activate it with
`source .venv/bin/activate`, install the same extras and use `cp .env.example .env`.

Host commands require `bash` on POSIX or `pwsh` (falling back to `powershell`) on Windows.
Each invocation starts a new non-interactive shell without profiles; commands must carry their
own environment changes and cannot rely on a previous call's `cd` or activation. Shell runs
with the service user's filesystem and network access, without PathScope or automatic
checkpoints. See [host shell](../tools/host-shell.md) before deploying command execution.

The package is `luna-agent`; setuptools packages `core*` and `cli*`. Two console scripts are
installed:

| Command | Entry point | What it starts |
|---|---|---|
| `luna` | `cli.app:run` | the CLI REPL (also `python -m cli`) — see [CLI](../interfaces/cli.md) |
| `luna-web` | `core.app.server:run` | uvicorn with the HTTP server — see [HTTP API](../interfaces/http-api.md) |

Configuration is read from the environment and `.env` (see
[LLM providers and configuration](../integrations/llm-providers-and-config.md)). Runtime state
goes to `~/.luna/`, never into the repository.

The runtime version shown in the CLI banner comes from installed package metadata
(`importlib.metadata.version("luna-agent")`), so `pyproject.toml` is the single source of truth;
running from source without an install shows `0.0.0+dev`.

## Code quality

| Tool | Settings |
|---|---|
| ruff | target py311, line length 100, rules `E F I UP B ASYNC` |
| black | target py311, line length 100 |
| mypy | Python 3.11, `disallow_untyped_defs`, `ignore_missing_imports`, warn on unused ignores |

```powershell
ruff check . ; black . ; mypy core
```

## Tests

`pytest` runs the offline suite. Defaults in `pyproject.toml`: `asyncio_mode = "auto"`,
`testpaths = ["tests"]`, the repo root on `sys.path`, `--import-mode=importlib` (so same-named
test files in different folders do not clash), and `-m 'not integration'`, which excludes live
tests. Live tests run with `pytest -m integration`; the DeepEval scenarios with
`deepeval test run tests/evals -m integration`. Details on
[tests and live evals](../testing/tests-and-live-evals.md).

## Docker

`docker/Dockerfile` builds a two-stage image for the HTTP server:

- **builder**: `python:3.11-slim`, a venv in `/opt/venv`, `pip install .` from `pyproject.toml`
  and `core/` only (the CLI package is not copied, so the image is server-only);
- **runtime**: `python:3.11-slim` with `bash`, `jq`, `git` and `libgomp1`, the venv, `core/`,
  `scripts/`, a copy of `core/procedures/` at `/procedures/` (the runtime itself still reads the
  prompts from the package), and `devfront/static/`; runs as `appuser` (uid 1000) on port 8000.

Configuration is not baked into the image. `docker/docker-compose.yml` builds the image from the
repo root, maps port 8000 and passes `../.env` as `env_file`. Sessions live inside the container
under `~appuser/.luna/sessions` and die with it.

In this deployment the command host is the container, so shell tasks have `appuser`'s access
inside it and to any explicitly mounted resources. Bash is already installed by the image.

Caveats in the current tree:

- The Dockerfile copies `devfront/static/`, but `devfront/` is listed in `.gitignore` while the
  web UI is being reworked, so a build from a clean checkout fails at that step unless the
  folder exists locally.
- `libgomp1` is installed for `fastembed`, which is still a declared dependency but is no longer
  used by the code (see [RAG](../integrations/rag-knowledge-base.md)).

## Helper scripts

| Script | Purpose |
|---|---|
| `scripts/dump_tool_schemas.py` | print the tools in OpenAI function-calling format, exactly as the model sees them; `--scope`, `--mode`, `-n`, `--names-only` |
| `scripts/inspect_chat_model.py` | send one prompt through `build_chat_model` and show stream chunks and the aggregate (reasoning patch included) |
| `scripts/list_gpustack_models.py` | list models on the configured GPUStack |

## What is not in the repository

`.gitignore` keeps local-only material out: `.env`, `.mcp.json`, `devfront/`, `specs/` (feature
specs and plans, one folder per feature), `notes/`, `tech-debt/` and `docs/tech-debt.md` (the
tech-debt registry), session working folders, eval run artifacts (`tests/evals/.runs/`) and the
transient OpenWiki run state (`openwiki/.run.json`).

## Documentation workflow

OpenWiki generates the project documentation from repository sources. Start at the
[quickstart](../quickstart.md) for the task map. The project defines the scope and voice
in `openwiki/INSTRUCTIONS.md`. Private material is excluded by `.openwikiignore`.

## Release notes

`CHANGELOG.md` records released and unreleased work using Keep a Changelog and Semantic Versioning.
