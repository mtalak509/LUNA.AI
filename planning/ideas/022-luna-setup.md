# 022. Configure providers and choose a session model with luna setup

- id: 022
- status: done
- source: own
- value: high

## Why

After installing LUNA, users should be able to connect a model and start a conversation
without editing files. Changing the default should leave existing conversations intact.

## Delivery boundary

The interactive wizard and `/setup` share keyboard controls. Each provider has one
connection. OpenAI and Anthropic use exact account IDs with models.dev capability
checks. OpenRouter, Ollama and OpenAI Compatible also allow manual IDs. The compatible
entry covers GPUStack, vLLM and other servers using Chat Completions or Responses.
The optional tool test asks for consent before sending a potentially billable request.

The new format requires setup again. Preserve the previous configuration on first save
and allow viewing old unbound conversations. New sessions keep the original provider,
API root, protocol and model. Updating a key alone does not change that binding.

Linux offline checks include two models across restart, changed credentials, a blocked
endpoint change and local HTTP simulations. Live DeepEval runs and native Windows
verification remain outstanding. See [016](016-npm-delivery.md) for release checks.

## Why this is LUNA

One local setup flow serves both npm and standalone installs. Each conversation keeps
its original model and history together.

## Out of scope

Switching models within a session, automatic fallback and per-subagent model selection.
