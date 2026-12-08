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
  - id: openwiki-source-c1e1fa61ad4e716d4bd46cea
    resource: repo://core/agent/cutover.py
  - id: openwiki-source-b3b30b817c9c2ba06d7f090a
    resource: repo://core/agent/shell/posix_process.py
  - id: openwiki-source-b7a3fbd681395fd1518b26c1
    resource: repo://core/agent/shell/windows_process.py
  - id: openwiki-source-3a88e4d15da7c9e7b69e7b29
    resource: repo://core/app/server.py
  - id: openwiki-source-5be27729131e30130689f927
    resource: repo://docker/docker-compose.yml
  - id: openwiki-source-7f1ca00753e95588bc8efa39
    resource: repo://docker/Dockerfile
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
generated: { by: "codex", at: "2026-12-08T18:36:43.944Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-08T18:36:43.944Z
---

# Development setup, tooling and deployment

Install the package into a Python 3.11 virtual environment, then run `luna` in a project directory or start `luna-web` to use the local API.

## Local development

The luna-agent package requires Python >=3.11,<3.12, packages core* and cli*, and installs console scripts luna (cli.app:run) and luna-web (core.app.server:run). The CLI banner version is read from the installed luna-agent package metadata, falling back to 0.0.0+dev when not installed.

ruff and black use target py311 and line length 100, ruff selects E, F, I, UP, B and ASYNC, and mypy disallows untyped defs. pytest runs in asyncio auto mode with importlib import mode and excludes integration-marked tests by default.

## Docker

The two-stage Docker build installs the `core` and `cli` packages in a virtual environment. The runtime includes the procedures and starts the API as `appuser` on port 8000. Compose publishes port 8000 on loopback, imports optional provider variables from the host user’s `~/.luna/.env`, and persists the container’s LUNA home in `luna-user-home`. External projects must be accessible at their saved paths inside the container.

Building and starting the API requires no browser assets. A native server mounts a static client only when the directory exists. Shell starts Bash without profiles on POSIX and non-interactive profile-free PowerShell on Windows, preferring pwsh and falling back to powershell; the Docker runtime includes Bash and runs as appuser.

## Upgrading

When upgrading legacy storage, stop old writers and copy any workspaces you want to keep before running `python -m core.agent.cutover --retire-legacy`. The command deletes recognized legacy sessions and their files. With all CLI and server processes stopped, rerunning cutover also removes temporary session directories left by interrupted creation.

## Documentation and releases

OpenWiki generates repository documentation under openwiki/ and excludes private files from its source material. The transient OpenWiki run state openwiki/.run.json is git-ignored.

The changelog records release and unreleased work using Keep a Changelog and Semantic Versioning.
