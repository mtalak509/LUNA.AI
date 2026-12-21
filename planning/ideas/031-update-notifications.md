# 031. Notify users of updates at CLI startup

- id: 031
- status: accepted
- source: own
- value: high

## Why

Users should be able to see that a newer stable version exists and choose how
to update without leaving the CLI to look up installation instructions.

## What changes

On each launch of `luna`, check the latest stable GitHub Release for
`mtalak509/LUNA.AI` once. Allow at most one second for the entire check.
Continue startup silently on timeout, network failure or an unusable response.
Never display a late notification after the prompt appears.

Compare the release tag with the installed version using semantic version ordering.
Only show a notice when the release is newer. Display the current and available
versions together with the unchanged banner. Add two lines below the installed
version. Highlight the new version and dim the update instructions.

    Update available: vX.Y.Z · npm install -g luna-core@latest
    Download: https://github.com/mtalak509/LUNA.AI/releases/latest

Continue directly to the prompt without asking for confirmation.

## Why this is LUNA

Startup works offline and users decide when to upgrade. The first npm delivery
in [016](archive/016-npm-delivery.md) shipped independently.

## Out of scope

Installation method detection, npm registry checks, caching, configuration
switches, background polling, automated downloads and self-updates.
