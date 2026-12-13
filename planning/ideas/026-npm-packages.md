# 026. Package and publish the CLI through npm

- id: 026
- status: shaped
- source: own
- value: high

## Why

One command should install the correct standalone build for the user’s machine.

## What changes

Create a small launcher and version-matched platform packages from [024](024-standalone-cli.md). Select by OS
and architecture. Preserve working directory, terminal streams, exit codes and interrupts.
Explain unsupported platforms and missing optional packages. Confirm package names and
ownership before publishing.

First test npm pack and a local installation using a disposable prefix and local packages.
Verify global installation and npx on clean hosts. Upgrade and roll back while retaining
profiles, keys and sessions. After [025](025-release-builds.md) passes and the maintainer approves, publish
platform packages first, verify them, then publish the launcher and test a registry install.

## Why this is LUNA

The launcher delivers the same native CLI without a separate Python installation.

## Out of scope

Bundling credentials, publishing unverified builds and building Python on the user’s machine.
