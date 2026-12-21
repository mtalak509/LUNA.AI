---
type: integration
title: LLM providers and configuration
description: "Connect a provider, choose a model, test tool calling and troubleshoot OpenAI-compatible servers and saved sessions."
tags: [configuration, llm, providers, openai, anthropic, ollama, vllm]
sources:
  - id: openwiki-source-ca6cb4b1a14fd7969dfae3ec
    resource: repo://CHANGELOG.md
  - id: openwiki-source-a87578127072d9fd00cf3737
    resource: repo://cli/app.py
  - id: openwiki-source-0999e357957975c8879ee999
    resource: repo://cli/commands.py
  - id: openwiki-source-e13a15b5cc7a57381f834b96
    resource: repo://cli/setup/connection.py
  - id: openwiki-source-5b57ef5e189991710fc2438c
    resource: repo://cli/setup/flow.py
  - id: openwiki-source-55e3e692118661241869660c
    resource: repo://cli/setup/models.py
  - id: openwiki-source-859c4858a8710d0c6d1a3bb0
    resource: repo://cli/setup/navigation.py
  - id: openwiki-source-e6c5e7f8fd1624978dd0395b
    resource: repo://cli/setup/probe.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-0f6198e7506baea3413732f1
    resource: repo://core/agent/catalog.py
  - id: openwiki-source-07e76361ddee296c51381ff5
    resource: repo://core/agent/session.py
  - id: openwiki-source-27ee44b17a928f4d359d8b25
    resource: repo://core/config.py
  - id: openwiki-source-ad790b282340d8b7d69fbf00
    resource: repo://core/credentials.py
  - id: openwiki-source-027132706b67613d557cf311
    resource: repo://core/providers/anthropic.py
  - id: openwiki-source-c6e73c96bf106d86f36b6e6a
    resource: repo://core/providers/base.py
  - id: openwiki-source-0d871ba92949ca5a2ff0c5ec
    resource: repo://core/providers/catalog.py
  - id: openwiki-source-b89da5e55e19fbb2f897bff7
    resource: repo://core/providers/history.py
  - id: openwiki-source-96814fddbfba9dec60e72ee5
    resource: repo://core/providers/ollama.py
  - id: openwiki-source-de1133cfcf7b135191fe398d
    resource: repo://core/providers/openai_compatible.py
  - id: openwiki-source-2af17cd6c71fc68de58599ee
    resource: repo://core/providers/openai.py
  - id: openwiki-source-667e0818042a11691ee173ad
    resource: repo://core/providers/openrouter.py
  - id: openwiki-source-ae8bc5ca643e7d8837a54196
    resource: repo://core/providers/probe.py
  - id: openwiki-source-373836ae53305510d1eb9182
    resource: repo://core/providers/registry.py
  - id: openwiki-source-7bd555ba911ea04961aa830e
    resource: repo://core/settings_store.py
  - id: openwiki-source-dd6d43bd245d9750fa6557e4
    resource: repo://tests/cli/test_setup_models.py
generated: { by: "codex", at: "2026-12-21T17:48:37.665Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-21T17:48:37.665Z
---

# LLM providers and configuration

Start `luna` in your project. On first launch choose **Get started**, select a provider and configure its connection. Choose a model, run or skip the connection test, then choose **Save and start**. Use the arrow keys and Enter to select an item. Esc goes back. Ctrl+C or Ctrl+D cancels setup.

Run `luna setup` from a terminal or enter `/setup` inside LUNA to edit settings later. **Providers** manages one connection for each provider. **Default model** changes what new conversations will use. Use `/reset` to begin a new conversation. The current session keeps its original model.

## OpenAI Compatible

> [!WARNING]
> **An OpenAI-compatible server may require a server-specific patch or adapter to work with LUNA.** A successful connection does not guarantee correct streaming, reasoning events or tool calls. LUNA uses LangChain’s standard converter. The previous GPUStack/vLLM patch for `response.reasoning_text.delta` and `response.reasoning_text.done` is gone. On deployments that relied on it, reasoning may disappear from the stream even when the final answer arrives.

For GPUStack, vLLM or a custom gateway, choose **OpenAI Compatible**. Enter the API root including its version prefix, for example `http://localhost:8000/v1`. Leave off the method path such as `/chat/completions`. Select **Chat Completions** (the default) or **Responses API** to match your server. To reproduce the former GPUStack protocol, select Responses API. Enter a key or explicitly continue without one.

If the server returns text but the agent cannot use tools, check the selected API type and the deployed model’s tool support. Run the optional test to check a complete tool exchange. Treat missing reasoning events separately. A successful tool test does not check every streaming event.

## Choosing a model

| Connection | Inference API | How the picker identifies eligible models |
| --- | --- | --- |
| OpenAI | Responses | Account IDs matched exactly against models.dev |
| Anthropic | Messages | Account IDs matched exactly against models.dev |
| OpenRouter | Chat Completions | Text modalities and tool support reported by the provider |
| Ollama | Chat Completions | Installed models advertising completion and tools |
| OpenAI Compatible | Selected protocol | Explicit text and tool capabilities reported by the server |

OpenAI, Anthropic and OpenRouter require a key. Ollama accepts a server URL and an optional key. LUNA builds Anthropic models with `ChatAnthropic` and the other connections with `ChatOpenAI`.

For the OpenAI account connection, LUNA uses a `ChatOpenAI` subclass that defaults to `strict=False` when binding ordinary tools for Responses. This keeps optional arguments optional. An explicit strict setting takes precedence.

OpenRouter offers **Enter model ID manually** first. Only **Browse available models** requests the catalog. Type to filter by ID, then use the arrows and Enter. Esc returns to the two choices. If discovery fails, retry or enter an ID manually.

For other providers, use **Search models** to filter by ID. Ollama and OpenAI Compatible also allow manual entry. Supply the full ID, including any provider prefix. Manual entry bypasses capability checks.

**Test connection** may incur charges. LUNA asks the chosen model to call a local echo tool with a synthetic value and checks the matching result and final response. The test uses no conversation history. **Skip test** lets you proceed without making an inference request.

For OpenAI and Anthropic the picker also checks text input, text output and tool calling against [models.dev](https://models.dev/api.json). It excludes deprecated and unknown entries. LUNA caches the catalog under `~/.luna/cache/models.dev/` for 24 hours. **Refresh models** forces revalidation. If a fetch fails, a warning identifies stale data. Without a usable copy, retry discovery later. An existing session does not need the catalog to run.

The saved API type also determines how LUNA replays history. OpenAI and compatible connections using Responses remove stale item IDs from the working copy. Chat Completions and Anthropic Messages reuse the stored messages unchanged.

## Credentials and upgrades

Preferences live in `~/.luna/config.toml`. Keys come from the process environment or owner-only `~/.luna/.env`. LUNA ignores project-local settings. The editor identifies active overrides such as `OPENROUTER_API_KEY`. An authorized environment key takes precedence. When the server changes, review the displayed address before authorizing a key for that destination. Changing the default endpoint or protocol also requires choosing a model again.

Run setup again for the old configuration format. The first explicit save backs up the original TOML. The optional top-level `enabled_tools` list restricts the tool pool. An empty list disables every tool. Legacy RAG and embedding settings are ignored and retired knowledge-base tools are filtered out.

Each [saved session](../concepts/sessions-and-storage.md) records the provider, API root, protocol and model ID. Rotating a key preserves this binding. If the connection is removed or points elsewhere, restore the original connection and credentials or use `/reset`. Older conversations without a binding remain available for viewing.
