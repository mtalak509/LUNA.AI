# 016. Deliver the local CLI through npm

- id: 016
- status: done
- source: own
- value: high

## Why

Users should be able to install LUNA on a clean machine with Node.js and npm, open a project
and start a conversation without installing Python or cloning the repository.

## Delivered

The public CLI ships through npm for Linux x64 and Windows x64. The Windows
diagnostic on 2026-12-18 confirmed a live conversation, file operations,
PowerShell and delegation. It did not record interactive setup or keyboard checks.

The [maintainer skill](../../../.agents/skills/luna-npm-publish/SKILL.md) starts
after a release tag is pushed. [PR #13](https://github.com/mtalak509/LUNA.AI/pull/13)
completed the delivery work. Release 0.4.1 was the first public launcher version.
The first upgrade and rollback between public versions are checks for the next release.

## Pre-release handoff · 2026-12-18

- Done — 024 standalone build and 026 local npm installation on Linux x64.
  The preview uses the 0.3.1 version string. The v0.3.1 tag predates this packaging work.
- [022](022-luna-setup.md) adds provider setup and session bindings. Offline tests
  cover two defaults across a restart and both compatible protocols.
- The Linux x64 preview passed a real OpenRouter conversation, file operations,
  shell tasks, delegation and session reopening on Ubuntu 26.04 with Node 22.22.1
  and npm 9.2.0.
- Global offline installation of both local tarballs passed 0.3.1 → 0.3.2 → 0.3.1.
  The private 0.3.2 build changed only the version in a disposable checkout.
  Both versions opened the existing conversation. The original profile matched
  its backup byte for byte after rollback. A separate loopback test continued a
  conversation created on 0.3.2 after reverting to 0.3.1. Repeat with real releases
  when the profile format changes.
- [025](025-release-builds.md) passed a Linux and Windows release rehearsal.
  At rehearsal time, interactive Windows checks and the first tagged run were pending.
- Before public release, confirm npm ownership and availability for all three names.
  Keep the preview private until release checks pass and the maintainer approves.
  Publish and verify both platform packages before the launcher, then check a registry install.

## What changes

Use this sequence for the first npm release.

1. Prove standalone packaging ([024](024-standalone-cli.md)) and a local npm install ([026](026-npm-packages.md)) first on Linux x64. Repeat native Windows checks through 025.
2. Verify [luna setup](022-luna-setup.md) with provider connections, model selection
   and a fixed model per session. Start with OpenRouter and Ollama for the install test.
3. Verify the first successful turn, then check that upgrades and rollbacks preserve
   settings, credentials and session bindings.
4. Automate [release checks](025-release-builds.md) and publish the verified
   [npm packages](026-npm-packages.md) with maintainer approval.

## Package names

Use `luna-core` for the launcher, `luna-core-linux-x64` and `luna-core-windows-x64`
for the native packages. Keep the terminal command `luna`. Verify registry availability
and ownership before the first publication.

## Release verification

User-facing startup notifications are tracked separately in
[031](../031-update-notifications.md) and do not block the first npm release.

The [publication workflow](../../../.github/workflows/publish-npm.yml) now checks
installation, upgrade and rollback on Linux and Windows after publication.

On the next public release, review both jobs. Confirm clean
installation from latest, upgrade from the previous stable launcher and
rollback, including the CLI version and help after each install.
Test profile migration separately when the storage format changes.

## Why this is LUNA

The installed CLI runs locally from the project directory and keeps state in ~/.luna/.

## Out of scope

HTTP deployment, a new terminal UI and automatic version bumps.
