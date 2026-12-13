# 016. Deliver the local CLI through npm

- id: 016
- status: accepted
- source: own
- value: high

## Why

Users should be able to install LUNA on a clean machine with Node.js and npm, open a project
and start a conversation without installing Python or cloning the repository.

## What changes

Use this sequence for the first npm release.

1. Prove standalone packaging ([024](024-standalone-cli.md)) and a local npm install ([026](026-npm-packages.md)) first on Linux x64. Verify Windows x64 through 025 as soon as the build recipe is ready.
2. Implement [luna setup](022-luna-setup.md) with provider connections, model selection
   and a fixed model per session. Start with OpenRouter and Ollama for the install test.
3. Verify the first successful turn, then check that upgrades and rollbacks preserve
   settings, credentials and session bindings.
4. Automate [release checks](025-release-builds.md) and publish the verified
   [npm packages](026-npm-packages.md) with maintainer approval.

## Why this is LUNA

The installed CLI runs locally from the project directory and keeps state in ~/.luna/.

## Out of scope

HTTP deployment, a new terminal UI and automatic version bumps.
