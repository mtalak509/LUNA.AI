# 024. Build a standalone CLI for each supported platform

- id: 024
- status: done
- source: own
- value: high

## Why

npm needs a runnable payload that includes Python and runtime dependencies.

## Outcome

Completed the PyInstaller OneDir build tooling for Linux x64 and Windows x64.
The Linux archive passed offline checks on Ubuntu 24.04 x64 without a separate Python installation.
[025](025-release-builds.md) verified the Windows ZIP, executable and PowerShell on
a native Windows runner. Interactive Windows terminal checks remain open.

## Build requirements

Include procedure files, metadata and dynamically loaded dependencies. Exclude user data,
secrets and server components. Measure size and startup time before choosing the final layout.
Run on a clean host without Python. Check terminal input, cancellation, project paths with
spaces, tool execution, and saved sessions. Repeat with [022](022-luna-setup.md) when available.

## Why this is LUNA

One platform build can serve both npm and a downloadable release archive.

## Out of scope

Publishing packages ([026](026-npm-packages.md)) and claiming support for untested platforms.
