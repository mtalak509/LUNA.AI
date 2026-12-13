# 022. Configure providers and choose a session model with luna setup

- id: 022
- status: accepted
- source: own
- value: high

## Why

After installing LUNA, users should be able to connect a model and start a conversation
without editing files. Changing the default should leave existing conversations intact.

## What changes

1. Offer `luna setup` on an unconfigured interactive launch. Allow users to run it again
   to manage connections. Skip prompts in noninteractive runs. Mask key input and preserve
   working settings on cancellation or failure.
2. Keep OpenRouter, Ollama and GPUStack. Add direct OpenAI, Anthropic, vLLM and custom
   OpenAI-compatible endpoints. Use LangChain chat integrations throughout, including
   `ChatOpenAI` and `ChatAnthropic` from `langchain-anthropic`. Reuse LangChain's streaming
   and tool calling. Verify a tool round trip for each provider.
3. List models for the selected connection. Support search, refresh and manual IDs when
   discovery fails. Flag unknown tool support. Ask before running a billable test.
4. Save named connections, model choices and the default in `~/.luna/config.toml`.
   Read credentials from the environment or owner-only `~/.luna/.env`. Preserve existing
   profiles and show active environment overrides. Keep keys out of logs and sessions.
5. Bind the provider, endpoint and model ID to each new session. Reuse that binding on
   resume, even if the default changes. If unavailable, explain how to restore access
   or start a new session. Never silently send history to another endpoint.

Verify with two saved models. Start session A, change the default, start session B,
restart LUNA and confirm that each session still uses its original model.

## Why this is LUNA

One local setup flow serves both npm and standalone installs. Each conversation keeps
its original model and history together.

## Out of scope

Switching models within a session, automatic fallback and per-subagent model selection.
