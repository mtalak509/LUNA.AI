---
type: operations
title: Development setup, tooling and deployment
description: Install the CLI, check the wheel, run development tools and upgrade session storage.
tags: [operations, development, packaging, tooling, release]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-17T20:29:58.811Z
sources:
  - id: openwiki-source-ea70eb6c045047448e446296
    resource: repo://.gitignore
  - id: openwiki-source-e119253b3c3737247dc63f2a
    resource: repo://.openwikiignore
  - id: openwiki-source-ca6cb4b1a14fd7969dfae3ec
    resource: repo://CHANGELOG.md
  - id: openwiki-source-a87578127072d9fd00cf3737
    resource: repo://cli/app.py
  - id: openwiki-source-89d8131964331b4892ee1631
    resource: repo://cli/banner.py
  - id: openwiki-source-c1e1fa61ad4e716d4bd46cea
    resource: repo://core/agent/cutover.py
  - id: openwiki-source-07e76361ddee296c51381ff5
    resource: repo://core/agent/session.py
  - id: openwiki-source-b3b30b817c9c2ba06d7f090a
    resource: repo://core/agent/shell/posix_process.py
  - id: openwiki-source-b7a3fbd681395fd1518b26c1
    resource: repo://core/agent/shell/windows_process.py
  - id: openwiki-source-7bd555ba911ea04961aa830e
    resource: repo://core/settings_store.py
  - id: openwiki-source-f3c9ec7ea2affe600a288c94
    resource: repo://npm/luna.cjs
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
  - id: openwiki-source-2f4451fe1d240775131e8e4f
    resource: repo://scripts/build_standalone.py
  - id: openwiki-source-c25ca2d26e2574407930474f
    resource: repo://scripts/pack_npm.py
  - id: openwiki-source-9fe3a610596da7b7f2c71115
    resource: repo://setup.py
  - id: openwiki-source-e9e4480e00115fa039bd5f81
    resource: repo://tests/test_core_wheel.py
  - id: openwiki-source-c4c7dbaa8eeb568286094a2c
    resource: repo://tests/test_pack_npm.py
generated: { by: "codex", at: "2026-12-17T20:29:58.811Z" }
---

# Development setup, tooling and deployment

In a Python 3.11 virtual environment, run `python -m pip install -e '.[dev]'` from the checkout. Start `luna` in the project directory.

## Local development

The `luna-agent` package requires Python 3.11 and ships `core` and `cli` with one console command, `luna` (`cli.app:run`). The banner reads the checkout version from `pyproject.toml`, then falls back to installed metadata and finally `0.0.0+dev`.

ruff and black use target py311 and line length 100, ruff selects E, F, I, UP, B and ASYNC, and mypy disallows untyped defs. pytest runs in asyncio auto mode with importlib import mode and excludes integration-marked tests by default.

Shell starts Bash without profiles on POSIX and non-interactive profile-free PowerShell on Windows, preferring pwsh and falling back to powershell.

## Packaging

Setuptools stages each build in a temporary directory. The wheel regression test seeds an old build with removed modules and verifies that the new package excludes them.

### Standalone preview

Run `uv run --no-project --python 3.11 scripts/build_standalone.py` on the target x64 Linux or Windows host. The builder takes package sources from Git HEAD, installs a wheel in an isolated environment and freezes it with PyInstaller in console OneDir mode. Use `--output` with a new directory for repeat builds.

The builder compares bundled procedures with the wheel, checks the module inventory, extracts the archive and starts the executable twice in the same disposable home with an empty PATH to check its version, help and restart behavior. `report.json` records the archive digest, sizes, build revision and dependency versions.

Move the entire extracted `luna` directory together. Invoke `luna/luna` on Linux or `luna/luna.exe` on Windows from the project directory. The startup check alone does not verify interactive cancellation, shell commands or provider turns.

### Local npm preview

Run `python3.11 -m scripts.pack_npm dist/linux-x64` on a trusted Linux build. The packer checks the archive digest and bundled version, then writes two private tarballs to `dist/npm`. Use a fresh output directory for each run.

Install both local tarballs together with `npm install --global --prefix "$prefix" --offline --ignore-scripts --no-audit dist/npm/*.tgz` using a fresh temporary prefix. Add `$prefix/bin` to PATH on Linux. The public package named `luna` is unrelated to this preview.

The `luna` command needs Node.js. Its launcher selects the matching x64 package on Linux or Windows, checks its version and starts the native executable with the caller’s arguments, terminal streams and working directory. If the native package is missing, check that optional dependencies are enabled and reinstall both packages. Native Windows validation is pending.

## Upgrading

If you used the old provider settings, run `luna setup` after upgrading. The first explicit save backs up the previous TOML. Sessions without a model binding remain view-only. See the [setup guide](../integrations/llm-providers-and-config.md).

When upgrading legacy storage, stop old writers and copy any workspaces you want to keep before running `python -m core.agent.cutover --retire-legacy`. The command deletes recognized legacy sessions and their files. With all old processes stopped, rerunning cutover also removes temporary session directories left by interrupted creation.

## Documentation and releases

OpenWiki generates repository documentation under openwiki/ and excludes private files from its source material. The transient OpenWiki run state openwiki/.run.json is git-ignored.

The changelog records release and unreleased work using Keep a Changelog and Semantic Versioning.
