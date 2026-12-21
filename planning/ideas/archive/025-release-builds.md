# 025. Verify release builds with GitHub Actions

- id: 025
- status: done
- source: own
- value: high

## Why

Users need the same tested CLI whether they install from npm or download an archive.

## Verification · 2026-12-18

[Actions run 50304837657](https://github.com/mtalak509/LUNA.AI/actions/runs/50304837657)
passed on commit `be73612`. Both native builds passed session replay, Bash or
PowerShell execution, global installation and npx. Staging verified checksums
for two standalone archives and three npm tarballs. The preview uses the current
version string and is unrelated to the older v0.3.1 tag.

A separate Linux PTY check on the `5245006` build covered Esc, Ctrl+C, continued
input and double Ctrl+C exit. Windows interactive checks remain open. The npm
publication sequence was tested with a stub and offline dry runs. The tag-only
draft and real registry publication have not been exercised.

## Maintainer workflow

- **Rehearsal.** Run Actions → Release builds → Run workflow. The workflow tests
  the selected revision, builds Linux and Windows x64 archives, then runs both
  distributions in fresh jobs. Local HTTP fixtures exercise a shell turn, session
  replay, global npm installation and npx. No real provider or npm account is needed.
  Rehearsal tarballs are private. No draft or publication is created.
- **Release candidate.** Prepare the version in `pyproject.toml` and a matching
  `## [X.Y.Z]` entry in `CHANGELOG.md`. Push the maintainer-created `vX.Y.Z` tag.
  Successful checks produce a `verified-<commit>` Actions artifact and a draft
  GitHub Release with the changelog entry, both standalone archives and
  `SHA256SUMS`. Review the draft, verify the download with `sha256sum --check
  --ignore-missing SHA256SUMS` on Linux, then choose **Publish release** when ready.
- **npm.** Independently run Actions → Publish to npm from `main` with the same
  tag while the verified artifact is retained. Confirm control of all three names
  and configure npm authentication for the `npm` GitHub environment first.
  Use a scoped `NPM_TOKEN` secret for initial publication or configure trusted
  publishing for `publish-npm.yml` on each existing package. The workflow reuses
  the exact checked tarballs, verifies registry integrity for each native package
  before the launcher, then checks clean installation, upgrade and rollback
  on Linux and Windows. A retry skips existing
  versions only when their integrity matches.

Record interactive setup and Windows keyboard checks separately on a native terminal.
See [016](016-npm-delivery.md) for delivery results and profile migration checks.

## Why this is LUNA

Repeatable builds let a small team verify multiple native environments.

## Out of scope

Automatic version bumps, unattended releases and container images.
