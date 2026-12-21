---
name: luna-npm-publish
description: Publish an existing pushed LUNA release tag to npm, check public availability, or diagnose and resume an interrupted LUNA npm delivery. Starts after tagging. Excludes release preparation and user CLI updates.
---

# LUNA npm delivery

Work in `mtalak509/LUNA.AI`. Read the current `.github/workflows/publish-npm.yml`,
`scripts/publish_npm.sh` and `scripts/verify_npm.sh` before acting. Never bump versions,
create or move tags, publish a GitHub draft, or upload local tarballs as part of this skill.

## Establish state

- For status or diagnosis, stay read-only. If no version was specified, inspect public
  latest and recent runs. For publication resolve one explicitly authorized tag
  matching `^v[0-9]+\.[0-9]+\.[0-9]+$`. Use TAG for the tag and V for its numeric part.
- Check all three packages (`luna-core-linux-x64`, `luna-core-windows-x64`, `luna-core`)
  with `npm view PACKAGE dist-tags.latest` and `npm view PACKAGE@V dist.integrity`.
  Use `--registry=https://registry.npmjs.org --prefer-online`. Distinguish missing versions
  from network or authorization failures. Never advance an older tag over a newer latest.
- Inspect `gh run list --workflow publish-npm.yml --json databaseId,displayTitle,status,conclusion,url`.
  Confirm the target tag from the title or logs. Dispatch runs use main's SHA.
  Follow an active run with `gh run watch RUN_ID --exit-status` instead of starting another.
  If already public, inspect verification results before considering any retry.

## Publish a requested version

1. Resolve `gh api "repos/mtalak509/LUNA.AI/commits/$TAG" --jq .sha`. Find the matching
   `gh run list --workflow release.yml --event push --commit "$SHA" --json databaseId,headBranch,status,conclusion,url`
   entry with headBranch equal to TAG. Wait for success. Check the unexpired
   `verified-$SHA` artifact, its commit, SHA256SUMS and three package names and versions.
   Download into a fresh temporary directory with `gh run download RUN_ID -n "verified-$SHA" -D DIR`.
   Check the draft or release and standalone assets via `gh release view "$TAG"`.
   GitHub release visibility is independent of npm publication.
2. Report the tag, build and registry state. Obtain maintainer approval for npm publication
   of that version unless already explicitly granted. A request to check availability
   or a pushed tag alone grants no publication approval.
3. Run `gh workflow run publish-npm.yml --ref main -f tag="$TAG"`. Identify the new run
   for this tag, watch through both verification jobs and inspect failed steps with
   `gh run view RUN_ID --log-failed`. Never print secrets or bypass environment approvals.

## Verify and recover

- The publisher checks each native archive against public SHA-512 integrity before
  publishing the launcher. Allow up to 30 minutes per package for npm processing.
  For a partial upload inspect pending npm processing and Staged Packages before retrying.
  Stop on mismatched integrity, unknown upload state, or missing verified artifacts.
  Resume an authorized, confirmed partial release through the same workflow and tag
  only after resolving the cause. Existing matching archives are skipped.
- If only verification failed, inspect registry propagation and the failing OS.
  Once a transient cause clears, rerun only failed verification jobs with
  `gh run rerun RUN_ID --failed` when retry is authorized. Stop on a repeated failure.
  Never republish to fix installation errors or change public dist-tags for a rollback test.
- Report links, versions, latest and integrity evidence per package, and Linux/Windows
  clean install, previous stable → latest → previous, CLI version and help results.
  Distinguish publication from verification. Mark skipped or unobserved checks explicitly.
  These checks cover package delivery only. Profile migrations need separate testing
  when the storage format changes.
