# 028. Move built-in RAG to Enterprise

- id: 028
- status: building
- source: own
- value: high

## Why

The CLI imports the Qdrant client even when knowledge base search is disabled.
Remove that requirement before building standalone distributions in 024.

## What changes

- Preserve search previews, full references, remote embeddings, Qdrant configuration
  and tests in Enterprise. Verify both enabled and disabled operation.
- Remove the built-in tools, services, prompt instructions, Qdrant client and FastEmbed
  from Core. Verify a clean CLI install without those dependencies.
- Ignore retired user settings and tool names without widening an explicit allowlist.
  Keep local file search available.

## Why this is LUNA

A user can work with a local project without provisioning a shared knowledge base.

## Out of scope

New retrieval backends, data migration, standalone packaging and npm publication.
