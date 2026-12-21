# 027. Separate LUNA Core and Enterprise

- id: 027
- status: done
- source: own
- value: high

## Why

Users should be able to install and run the local CLI without a web server or Docker.
Preserve the existing server implementation and its tests before removing them from Core.

## What changes

- Preserve the HTTP routes, SSE, configuration, tests, Docker files and matching runtime
  from Core revision `35c0834` in the separate Enterprise repository. Compare the source
  trees and run the server tests independently of the updated Core checkout.
- Remove the HTTP service, `luna-web`, server dependencies and container build from Core.
  Keep `luna`, local sessions, tool execution and outbound provider clients working.
- Update installation guidance and retire the [browser proposal](../015-luna-web-frontend.md)
  from the Core roadmap. Only the proposal was available for preservation.
- Verify the Core test suite and inspect a clean wheel for server modules, entry points
  and dependencies. Check CLI startup without the removed dependencies.

The split in `d97bf3b` passed independent follow-up review. All four findings are
resolved. Both repositories now include the split on their main branches.

## Review results

- Core `d79b86f` isolates setuptools staging. A rebuild over the previous server build
  excluded the deleted modules and command. A regression test checks the wheel contents.
- Core installs runtime dependencies from `pyproject.toml`. The clean install started
  the CLI without FastAPI, Flask or Uvicorn. The requirements file no longer pins versions.
- OpenWiki `fdd3324` removes obsolete server instructions and documents CLI packaging.
- The server distribution has a distinct name. Use separate virtual environments because
  the two distributions still share module paths and the CLI command.

## Why this is LUNA

The terminal calls the agent directly. Keeping server deployment separate simplifies
the local installation targeted by [npm delivery](../016-npm-delivery.md).

## Out of scope

Rebuilding the browser client, implementing multi-user access, replacing the preserved
runtime snapshot with a versioned dependency and publishing npm packages.
