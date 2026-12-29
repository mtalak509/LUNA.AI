---
type: tool reference
title: File tools and output truncation
description: "Read, search and edit scoped files and retrieve complete tool output through luna://outputs/."
tags: [tools, files, truncation, editing, search]
sources:
  - id: openwiki-source-e1f3d5a721b9517f9aa6ba09
    resource: repo://core/agent/tools/files_tools.py
  - id: openwiki-source-bc779d44eeaa18d27c90f893
    resource: repo://core/agent/tools/fs_paths.py
  - id: openwiki-source-ab5a4aaa5b635da70e735b12
    resource: repo://core/agent/tools/tool_output.py
generated: { by: "codex", at: "2026-12-29T20:43:38.637Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-29T20:43:38.637Z
---

# File tools and output truncation

Start with `ls` or `find`, use `grep` to locate the text, and `read` the relevant window before editing. Ordinary paths are relative to the agent’s working directory. Session-owned inputs such as attachments have explicit read-only addresses.

## Reading and finding text

To inspect the end of a log, start with `read(path)`. If the result is truncated, it reports the total line count N. Use `read(path, offset=N, limit=1)` for its final line.

read returns the whole file without a window, or the requested offset/limit line window headed with the shown line range, and rejects offset/limit below 1 or an offset past the end of the file. grep matches lines with a Python regex over a file or folder, optionally narrowed by a glob, reports path:line: text, and silently skips undecodable files.

Directory listings and searches prune hidden or unauthorized entries. Recursive searches avoid linked directories. A readable file address, including a spill file, can be passed directly to `grep`.

`find` returns files only. A directory containing only subdirectories can produce no matches for `*`. Use `ls` to see those subdirectories. Both tools distinguish a missing path from a file supplied as the directory.

Use `ls(details=true)` to compare file sizes and modification times without opening the files. Each row adds two tab-separated fields, bytes and a UTC timestamp. A dash marks an unavailable field, including size for a directory.

For the first error and the lines around it, use `grep(pattern="ERROR", context=1, max_results=1)`. The matching line uses `path:line: text` and neighbours use `path-line- text`. Overlapping windows share lines. The limit counts matching lines across files and excludes context.

For a list of documents, use `grep(pattern="ERROR", files_only=true)`. Each matching path appears once. Here `max_results` limits paths, and `context` must be zero.

## Editing files

edit requires old_string to occur exactly once unless replace_all is true, and write creates parent directories before overwriting the whole file. `write`, `edit`, and `rm` declare `is_write=True` and resolve their targets through the writable working zone. `read`, `ls`, `find`, and `grep` are read-only.

`rm` removes a file or an empty directory. It refuses the working zone root and paths redirected through links. A non-empty directory stays intact, even when `ls` hides the entries inside it.

## Handling large results

Tool output is limited to 2000 lines or 50 KB; OutputTruncator cuts on line boundaries and only byte-cuts a single oversized line without splitting characters. ls, find and grep all declare the head truncation strategy.

When `ls`, `find`, or `grep` exceeds its output budget, the tool writes the complete result under the session-owned, agent-specific output directory and returns a `luna://outputs/<name>` address. A failed spill asks the caller to narrow the query. read does not spill; cut_window cuts the selected lines first and then builds the header and note naming the shown lines and the exact offset to continue from.

For a saved `grep` result, the notice shows a `read` call for its last line. That offset belongs to the saved search output. Use the line numbers printed beside matches to read the original file.
