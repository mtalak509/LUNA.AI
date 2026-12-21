# 022. Configure providers and choose a session model with luna setup

- id: 022
- status: done
- source: own
- value: high

## Why

After installing LUNA, users should be able to connect a model and start a conversation
without editing files. Changing the default should leave existing conversations intact.

## Completion

Merged into `main` on 2026-12-18 in `09f2cc5`. The first-run wizard, `luna setup`
and `/setup` are complete. Opening a conversation through `/sessions` restores
its model binding and displays formatted history with tool previews.

## Delivery boundary

The interactive wizard and `/setup` share keyboard controls. Each provider has one
connection. OpenAI and Anthropic use exact account IDs with models.dev capability
checks. OpenRouter, Ollama and OpenAI Compatible also allow manual IDs. The compatible
entry covers GPUStack, vLLM and other servers using Chat Completions or Responses.
The optional tool test asks for consent before sending a potentially billable request.

The new format requires setup again. Preserve the previous configuration on first save
and allow viewing old unbound conversations. New sessions keep the original provider,
API root, protocol and model. Updating a key alone does not change that binding.

Linux offline checks covered two models across restart, changed credentials, a blocked
endpoint change and both compatible protocols. The maintainer also confirmed that
the affected OpenAI session resumed after the history replay fix.

## Release follow-up

Live DeepEval scenarios remain unverified. See packaged model checks and the
upgrade and rollback procedure in [016](016-npm-delivery.md) and native Windows verification
under [025](025-release-builds.md). Moving history preparation into providers
is a separate follow-up in [030](../030-provider-history.md).

## Why this is LUNA

One local setup flow serves both npm and standalone installs. Each conversation keeps
its original model and history together.

## Out of scope

Switching models within a session, automatic fallback and per-subagent model selection.
