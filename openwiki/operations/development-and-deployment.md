---
type: operations
title: Development setup, tooling and deployment
description: Install the CLI, check the wheel, run development tools and upgrade session storage.
tags: [operations, development, packaging, tooling, release]
sources:
  - id: openwiki-source-2f129f28d96febccca13e572
    resource: repo://.github/workflows/publish-npm.yml
  - id: openwiki-source-4d1d392666be6dfdd7a91a2e
    resource: repo://.github/workflows/release.yml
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
  - id: openwiki-source-f0177723ee6e071503b117fc
    resource: repo://scripts/publish_npm.sh
  - id: openwiki-source-5217e6c8edeb4ed5e80e8b49
    resource: repo://scripts/verify_npm.sh
  - id: openwiki-source-9fe3a610596da7b7f2c71115
    resource: repo://setup.py
  - id: openwiki-source-e9e4480e00115fa039bd5f81
    resource: repo://tests/test_core_wheel.py
  - id: openwiki-source-c4c7dbaa8eeb568286094a2c
    resource: repo://tests/test_pack_npm.py
  - id: openwiki-source-806962ee2fed3a647cdba7ba
    resource: repo://tests/test_release.py
generated: { by: "codex", at: "2026-12-29T20:17:15.842Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-29T20:17:15.842Z
---

# Development setup, tooling and deployment

On Linux x64 or Windows x64, run `npm install -g luna-core` and start `luna` in your project directory. npm installs one native dependency. On Windows, Node reports `win32` and the launcher loads `luna-core-windows-x64`. The GitHub artifact `build-win32-x64` uses the platform identifier. For a standalone installation, extract the matching archive from [GitHub Releases](https://github.com/mtalak509/LUNA.AI/releases/latest).

## Source installation

In a Python 3.11 virtual environment, run `python -m pip install -e '.[dev]'` from the checkout. Change to the project directory and run `python -m cli` from that environment to test the checkout. For [live evaluations](../testing/tests-and-live-evals.md), install `python -m pip install -e '.[dev,eval]'` from the repository root. Both sets of dependencies are defined in `pyproject.toml`.

## Local development

The `luna-agent` package requires Python 3.11 and ships `core` and `cli` with one console command, `luna` (`cli.app:run`). The banner reads the checkout version from `pyproject.toml`, then falls back to installed metadata and finally `0.0.0+dev`.

ruff and black use target py311 and line length 100, ruff selects E, F, I, UP, B and ASYNC, and mypy disallows untyped defs. pytest runs in asyncio auto mode with importlib import mode and excludes integration-marked tests by default.

Shell starts Bash without profiles on POSIX and non-interactive profile-free PowerShell on Windows, preferring pwsh and falling back to powershell.

## Packaging

Setuptools stages each build in a temporary directory. The wheel regression test seeds an old build with removed modules and verifies that the new package excludes them.

The wheel and standalone checks require both the English and Russian versions of the `init_memory` procedure used by `/init`. A missing procedure can otherwise go unnoticed until somebody runs the command.

### Standalone builds

Run `uv run --no-project --python 3.11 scripts/build_standalone.py` on the target x64 Linux or Windows host. The builder takes package sources from Git HEAD, installs a wheel in an isolated environment and freezes it with PyInstaller in console OneDir mode. Use `--output` with a new directory for repeat builds.

The builder compares bundled procedures with the wheel, checks the module inventory, extracts the archive and starts the executable twice in the same disposable home with an empty PATH to check its version, help and restart behavior. `report.json` records the archive digest, sizes, build revision and dependency versions.

Move the entire extracted `luna` directory together. Invoke `luna/luna` on Linux or `luna/luna.exe` on Windows from the project directory. The startup check alone does not verify interactive cancellation, shell commands or provider turns.

### Local npm preview

Run `python3.11 -m scripts.pack_npm dist/linux-x64` on a trusted Linux build. The packer checks the archive digest and bundled version, then writes two private tarballs to `dist/npm`. Use a fresh output directory for each run.

Install both local tarballs together with `npm install --global --prefix "$prefix" --offline --ignore-scripts --no-audit dist/npm/*.tgz` using a fresh temporary prefix. Add `$prefix/bin` to PATH on Linux. The public package named `luna` is unrelated to this preview.

The npm launcher needs Node.js. It selects the matching x64 package on Linux or Windows, checks its version and starts the native executable with the caller’s arguments, terminal streams and working directory. If the native package is missing, reinstall with `npm install -g --include=optional luna-core`. For a local build, reinstall both tarballs together.

## Upgrading

Run `npm install -g luna-core@latest` to upgrade. If you installed both local preview packages globally, [remove both from the original prefix](../../README.md#update-or-uninstall) before switching to npm.

If you used the old provider settings, run `luna setup` after upgrading. The first explicit save backs up the previous TOML. Sessions without a model binding remain view-only. See the [setup guide](../integrations/llm-providers-and-config.md).

When upgrading legacy storage, stop old writers and copy any workspaces you want to keep before running `python -m core.agent.cutover --retire-legacy`. The command deletes recognized legacy sessions and their files. With all old processes stopped, rerunning cutover also removes temporary session directories left by interrupted creation.

## Release and publication

A manual **Release builds** run tests private packages. Pushing a version tag builds publishable packages, checks installation on both native runners and creates a GitHub Release draft containing standalone downloads and checksums.

Run **Publish to npm** from `main` and supply the existing tag. The workflow downloads the verified tag build, checks its commit and checksums, and runs the publication script from `main`. A fix confined to that script can reuse the original artifacts.

After publication, Linux and Windows runners check `latest` for all three packages and install `luna-core` in a clean prefix. In a separate prefix they install the previous stable launcher, upgrade to `latest` and roll back. Each install must show the expected CLI version and help.

The script publishes Linux, Windows and then the launcher. It checks each version’s integrity before advancing and waits up to 30 minutes per package. A lone `0.0.0-stage` means wait. When older releases also appear, that marker can persist, so the script uploads a missing version. A retry verifies already published versions and stops on a digest mismatch.

## Documentation

OpenWiki generates the documentation under `openwiki/`. Start at the [task map](../quickstart.md). [Scope and voice](../INSTRUCTIONS.md) guide generation. The [exclusions](../../.openwikiignore) keep private material and the repository's own `LUNA.md` out of the source material. The [project memory workflow](../workflows/project-memory.md) is documented from the runtime and tests. Git ignores the transient run state in `openwiki/.run.json`.

The changelog records release and unreleased work using Keep a Changelog and Semantic Versioning.
