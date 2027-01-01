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
