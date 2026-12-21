# 032. Make CLI setup and long menus easier to navigate

- id: 032
- status: shaped
- source: own
- value: high

## Why

During the Linux npm installation test in [016](archive/016-npm-delivery.md), the
[setup wizard](archive/022-luna-setup.md) loaded the OpenRouter catalog immediately.
The banner and model list filled the terminal. Search, manual entry and Back
were below the visible area, even for users who already knew the model ID.

## What changes

- Offer manual model ID entry first for OpenRouter. Fetch the catalog only when
  the user chooses to browse. Manual entry must work without a catalog request.
- Keep search visible while browsing. Show a scrolling list sized to the terminal,
  starting with seven visible models in the prototype. Keep the selection in view
  when navigating or resizing. Avoid repeating the model ID in the display name.
- Review the banner and shared menus on narrow and short terminals. Keep essential
  actions visible and use consistent keyboard controls for selection and return.
- Collect further usability findings during 016. Check other providers separately
  before changing their model selection flows.

Prototype the first-run wizard and `/setup` in `references/cli/index.html` with
offline sample data before implementation. Test keyboard navigation with a long
catalog, an empty search result and a failed catalog request.

## Why this is LUNA

Users can start a session from a small terminal and enter a known model ID
without waiting for a large catalog. Browsing remains available for discovery.

## Out of scope

A full-screen UI, changes to provider authentication or session bindings, and
[tool output verbosity](013-cli-tool-output-modes.md).
