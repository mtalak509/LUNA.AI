---
type: integration
title: LLM providers and configuration
description: "Configure turn settings and provider credentials in the LUNA user home, choose a model provider and understand streaming."
tags: [configuration, llm, providers, openai, vllm]
sources:
  - id: openwiki-source-364a89a77ff1b7418dc1c6c3
    resource: repo://core/agent/base.py
  - id: openwiki-source-9cae2963ffbc49ec962d3395
    resource: repo://core/agent/bootstrap.py
  - id: openwiki-source-bddb0b8dc08e88549b6fd6f0
    resource: repo://core/agent/patches/langchain_openai_reasoning.py
  - id: openwiki-source-27ee44b17a928f4d359d8b25
    resource: repo://core/config.py
  - id: openwiki-source-ad790b282340d8b7d69fbf00
    resource: repo://core/credentials.py
  - id: openwiki-source-0142f61d6953fcfd87265988
    resource: repo://tests/agent/test_user_settings.py
generated: { by: "codex", at: "2026-12-13T17:57:01.149Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-13T18:45:55.489Z
---

# LLM providers and configuration

Each turn takes a fresh snapshot of model settings. Configure the assistant once in your user home to use the same provider from different project directories.

## User configuration

LUNA reads non-secret turn preferences from `~/.luna/config.toml` and provider keys from `~/.luna/.env`. Process environment variables take precedence over corresponding stored values. The current directory is never consulted for turn settings.

`LLM_PROVIDER` accepts `gpustack`, `openrouter` (the default) or `ollama`. Core ignores retired RAG, Qdrant and embedding settings. It skips `knowledge_base_search` and `knowledge_base_get_reference` in `enabled_tools` without changing the file. If those were the only entries, the agent has no tools.

## Model adapters and streaming

build_chat_model returns a ChatOpenAI for every provider with temperature 0: OpenRouter and Ollama use Chat Completions (Ollama with /v1 appended), while GPUStack uses the Responses API with output_version responses/v1.

The reasoning stream patch wraps langchain-openai's module-level Responses chunk converter so vLLM response.reasoning_text delta/done events become reasoning content blocks, delegates all other events to the original, and is idempotent. The reasoning patch is installed at import time of core.agent.base before any chat model is built.
