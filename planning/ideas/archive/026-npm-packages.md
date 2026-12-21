# 026. Package the CLI for local npm installation

- id: 026
- status: done
- source: own
- value: high

## Package names

Use `luna-core` for the launcher and `luna-core-linux-x64` and `luna-core-windows-x64`
for the matching native packages. The command stays `luna`.

## Completion boundary

Closed on 2026-12-13 after verifying local Linux delivery. The public release remains
open under [016](../016-npm-delivery.md). No packages have been published to npm.

## Local preview

The launcher and Linux x64 package installed from local tarballs and from a disposable
registry. Global installation and npx both opened the project in the caller's directory.
Fixture packages cover upgrade and rollback. Keep the generated packages private until
registry availability and ownership are confirmed, native Windows and release checks pass, and the
maintainer approves publication. Repeat migration checks with real releases and setup profiles.

## Why

One command should install the correct standalone build for the user’s machine.

## What changes

Create a small launcher and version-matched platform packages from [024](024-standalone-cli.md). Select by OS
and architecture. Preserve working directory, terminal streams, exit codes and interrupts.
Explain unsupported platforms and missing optional packages. Confirm registry availability and
ownership before publishing.

## Release follow-up under 016

Repeat npm pack and a local installation using a disposable prefix and local packages.
Verify global installation and npx on clean hosts. Upgrade and roll back while retaining
profiles, keys and sessions. After [025](025-release-builds.md) passes and the maintainer approves, publish
platform packages first, verify them, then publish the launcher and test a registry install.

## Why this is LUNA

The launcher delivers the same native CLI without a separate Python installation.

## Out of scope

Bundling credentials, publishing unverified builds and building Python on the user’s machine.
