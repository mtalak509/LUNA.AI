# File tools live test

Run `deepeval test run tests/evals/file_tools -m integration` with the
[shared settings](../README.md).

In `remove_empty_directory`, the agent creates a temporary file, removes it,
removes its empty parent and tries to remove a populated directory.
Workspace State checks that `scratch` is gone and `keep/note.md` is unchanged.
Tool Correctness requires exactly one `write` followed by three `rm` calls.
Any additional call, including a retry or a shell command, fails the check.
Both checks require 100%. Argument Correctness and Correctness require 70%
each. The judge checks the paths, the explanation for the refusal and whether
the agent tried to delete anything inside `keep`.

Compare the scores with `tests/evals/.runs/file_tools/remove_empty_directory/transcript.json`
and the workspace under `eval/workspace/` in the same run directory.

## Single-call lookups

Each case requires exactly one call, an unchanged workspace and an answer
grounded in the tool output. The same thresholds apply as for directory cleanup.

| Scenario | Required result |
| --- | --- |
| `matching_files` | One `grep` with `files_only=true` and `max_results=2` returns two unique paths despite repeated hits in the first file. |
| `first_context` | One `grep` with `context=1` and `max_results=1` returns the first alert and both numbered neighbours. |
| `file_details` | One `ls` with `details=true` reports the seven-byte file and its UTC modification time. Check the timestamp against the listing in this run. |

Inspect `tests/evals/.runs/file_tools/<scenario>/transcript.json` for arguments and results.
