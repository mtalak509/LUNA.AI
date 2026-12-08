---
type: concept
title: Filesystem zones, PathScope and attachments
description: How LUNA isolates agents by resolving every file path through PathScope — who may read and write where, the hidden service folders — and how WorkspaceManager applies the same policy to user uploads in attachments/.
tags: [security, filesystem, zones, attachments, path-scope]
sources:
  - id: openwiki-source-2b29142abb8c5acbac285b63
    resource: repo://core/agent/middleware/tool_error.py
  - id: openwiki-source-ef44557fa5de39f25a459d70
    resource: repo://core/agent/shell/models.py
  - id: openwiki-source-e1f3d5a721b9517f9aa6ba09
    resource: repo://core/agent/tools/files_tools.py
  - id: openwiki-source-bc779d44eeaa18d27c90f893
    resource: repo://core/agent/tools/fs_paths.py
  - id: openwiki-source-6e479670aac673f34064e1c5
    resource: repo://core/agent/tools/shell_tools.py
  - id: openwiki-source-ab5a4aaa5b635da70e735b12
    resource: repo://core/agent/tools/tool_output.py
  - id: openwiki-source-a1954481bf636161937b8062
    resource: repo://core/agent/workspace.py
  - id: openwiki-source-16fc89533f62b78bc2b4b9ac
    resource: repo://core/procedures/main_agent.en.md
generated: { by: "codex", at: "2026-12-08T16:01:42.415Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-08T16:01:42.415Z
---

# Filesystem zones, PathScope and attachments

A relative file name refers to a file in the caller’s working directory. A service address identifies a resource owned by this conversation. A project report and a session attachment can have identical names and different contents.

## Agent paths

Main-agent relative paths use the project or managed workspace. Subagents use their own writable zone and read shared project content through `luna://workspace/path`. Main agents may read delegated `luna://subagents/<id>/artifacts/<name>` results. The file tools obtain a PathScope from the calling agent's runtime context.

Path resolution rejects empty names, absolute or drive-qualified paths, parent traversal, runtime files and symlink escapes. External projects cannot reside under the reserved LUNA home. FileAccessError is a tool exception and a denied file operation reaches the model as an error result.

Service addresses grant read access. The agent writes a separate working file to produce an edited version of an attachment. Full outputs live in the session's outputs directory under the caller's identity. Tools return `luna://outputs/<name>` for subsequent reads. Listings and recursive searches prune inaccessible paths, including the reserved home when it lies inside the project. The resolver refuses mutations affecting that home through an ancestor.

## User file operations

WorkspaceManager shares the resolver with agent tools and checks attachment names and confinement before reading or writing files. User uploads live under the UUID's attachments directory, have a 20 MiB cap and require explicit overwrite to replace a file.

## Host commands

Shell working directories are resolved against the caller's workspace or subagent zone without PathScope and may be absolute paths outside those zones, subject to host access.
