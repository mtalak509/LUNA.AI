# 025. Verify release builds with GitHub Actions

- id: 025
- status: shaped
- source: own
- value: high

## Why

Users need the same tested CLI whether they install from npm or download an archive.

## What changes

Run offline checks and build [024](024-standalone-cli.md) on each supported OS.
For the first Windows x64 validation, build the ZIP on a native runner, extract it in
a fresh job and check `luna.exe` startup, version, sessions and PowerShell execution.
Record interactive terminal checks separately.

Verify version consistency,
run the install smoke tests from [026](026-npm-packages.md) and stage archives with checksums for a draft
GitHub Release. Exercise the workflow without publishing first. Failures must prevent
publication. The maintainer chooses the version, creates the tag and approves release.

## Why this is LUNA

Repeatable builds let a small team verify multiple native environments.

## Out of scope

Automatic version bumps, unattended releases and container images.
