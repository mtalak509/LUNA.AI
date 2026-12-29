---
type: testing
title: Tests and live evals
description: Run offline tests and live DeepEval scenarios, configure a separate judge and diagnose failures using workspace files, tool calls and conversation evidence.
tags: [testing, pytest, evals, deepeval, regression]
sources:
  - id: openwiki-source-ab74b4a68368843c06ab3eba
    resource: repo://tests/agent/test_shell_integration.py
  - id: openwiki-source-53f94c27226684dcf06ae901
    resource: repo://tests/evals/config.py
  - id: openwiki-source-9343d7cdc219182be2b1dbbc
    resource: repo://tests/evals/conftest.py
  - id: openwiki-source-00b39d326ae9e94f567f3291
    resource: repo://tests/evals/file_tools/.dataset.json
  - id: openwiki-source-8693cc4829302f59d0d9f13b
    resource: repo://tests/evals/file_tools/test_file_tools.py
  - id: openwiki-source-7d7075d33349ecde1b4043b8
    resource: repo://tests/evals/harness.py
  - id: openwiki-source-d7a4ab289eaeef09b5be00e3
    resource: repo://tests/evals/luna_md/.dataset.json
  - id: openwiki-source-405c883986bb55704a3450b2
    resource: repo://tests/evals/luna_md/driver.py
  - id: openwiki-source-5fa02c230a54646fdaa816bd
    resource: repo://tests/evals/luna_md/metrics.py
  - id: openwiki-source-063787efea44cc77f5a3ef2f
    resource: repo://tests/evals/luna_md/test_luna_md.py
  - id: openwiki-source-cfd4a4c0a85eb289d0d21478
    resource: repo://tests/evals/luna_setup/.dataset.json
  - id: openwiki-source-24b8f89332e9669b4760cc79
    resource: repo://tests/evals/luna_setup/test_luna_setup.py
  - id: openwiki-source-ad980eed34d8273627b05d8b
    resource: repo://tests/evals/metrics.py
  - id: openwiki-source-d5193a321e8e3cfe8991ce37
    resource: repo://tests/evals/project_sessions/test_project_sessions.py
  - id: openwiki-source-210e484a70b384d19050c598
    resource: repo://tests/evals/README.md
  - id: openwiki-source-8021ca2468f670779dfc05c3
    resource: repo://tests/evals/shell/.dataset.json
  - id: openwiki-source-10cf1f21ab973fcce7747e91
    resource: repo://tests/evals/shell/test_shell.py
  - id: openwiki-source-98274caf15f69dd27aa9bb30
    resource: repo://tests/evals/test_luna_md_driver.py
  - id: openwiki-source-b367dd0ecb819c96a273589e
    resource: repo://tests/evals/text_editing/.dataset.json
  - id: openwiki-source-d880b358fe220b07b999b739
    resource: repo://tests/evals/text_editing/test_text_editing.py
  - id: openwiki-source-5736a743bf6cd0ae9913ca5c
    resource: repo://tests/evals/truncation/.dataset.json
generated: { by: "codex", at: "2026-12-29T20:35:30.319Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-29T20:43:38.637Z
---

# Tests and live evals

Run `pytest` for offline regressions. Live scenarios add a real agent and an independent judge and are marked `integration`. Install the `eval` extra and run `deepeval test run tests/evals -m integration` for final acceptance.

## Collection and runner

The eval conftest disables DeepEval telemetry, skips collection when DeepEval is not installed, and marks every test in a feature subfolder of tests/evals as integration while modules directly in tests/evals stay offline.

ScenarioRunner copies a fixture to either a managed workspace or an external project, optionally seeds attachments, and runs a real turn on a shared event loop. It closes the session in finally, reads saved messages and writes transcript.json with tool calls and errors. The text editing tests build judge-backed metrics before running the agent so a missing judge fails early, and assert that the run produced no error events.

## Metrics and model configuration

Tool trajectory requires all expected tools in order (threshold 1.0), argument correctness and GEval correctness use the judge with threshold 0.7, and WorkspaceStateMetric compares files with normalized line endings.

Choose OpenAI or OpenRouter with `EVAL_PROVIDER` and set distinct `EVAL_AGENT_MODEL` and `EVAL_JUDGE_MODEL` values plus `EVAL_API_KEY` in `tests/evals/evals.env` or the process environment. OpenRouterJudge requests OpenRouter usage cost on each call, raises when the response lacks a billed cost, and refuses log-probability raw responses.

For a focused live run, replace `<feature>` in `deepeval test run tests/evals/<feature> -m integration` with a suite directory. The [setup instructions](../../tests/evals/README.md) list provider credentials and opt-in variables. Live calls can incur charges.

## Project memory across turns

Run `deepeval test run tests/evals/luna_md -m integration` with the configured model pair. The [nine scenarios](../../tests/evals/luna_md/README.md) exercise [project memory](../workflows/project-memory.md) through ordinary reports, initialization, saving, corrections, exceptions, forgetting, conflicting instructions, a declined write and repeated compaction.

The memory driver keeps one agent alive across turns until the scenario requests a restart. It excludes shell and delegation. For each turn, compare the transcript and evidence in `tests/evals/.runs/luna_md/<scenario>/` with the resulting workspace. The checks catch attempted writes even if the final bytes were restored.

### Diagnosing a failure

Start with `case.json` for the whole conversation. Compare each `turn-*/transcript.json` with `evidence.json` to see what the model received, which operations it requested and whether the user approved them. Copy the scenario directory before rerunning it. The next run replaces that directory.

**Memory Effects** checks required reads, confirmations, writes and the reported number and unit together. In `declined`, the unsaved rule survives compaction and resume. A fresh conversation must express 12,000,000 rubles as `12000 thousands`. An answer of `12 thousands` gets the unit right but fails the amount check. A high judge score cannot override that failure.

**Argument Correctness** uses a rubric specific to this suite. Relevant, permitted `ls`, `find` and `read` calls may overlap. A missing guide can be the expected result of a presence check. Unrelated targets, invalid arguments and unauthorized changes still count against the score. The threshold stays at 0.7.

### What each summary must retain

In `compaction_twice`, the original prefix still says thousands after the file changes to millions. The test forces compaction twice, leaving just the question after each summary. It checks the agent identity and prefix, then grades the two summaries separately from the reports. This distinguishes recalling a saved agreement from recovering the right number through a file read. Production [compaction thresholds](../architecture/history-and-compaction.md#compaction) stay unchanged.

Each summary must convey both the standing rule to report revenue in millions of rubles and the successful save. Indirect wording is fine. The judge may flag errors in the account of intermediate reads without lowering the score. The test checks the actual reads separately. DeepEval reports the main result and both summary grades for this one scenario, so a complete run of nine scenarios yields eleven results.

## Feature scenarios

The [file tools scenario](../../tests/evals/file_tools/README.md) checks that `rm` removes an empty directory and preserves a populated one. Workspace State checks that the temporary directory itself is gone, even if it contains no files. This scenario requires exactly one `write` followed by three `rm` calls. Even one extra call fails Tool Correctness.

Three more cases each require exactly one call. `grep` must return two distinct paths or the first alert with its neighbours. `ls` must report a file’s byte size and UTC modification time. Compare the answer with the actual listing because checkout times vary.

The [text editing example](../../tests/evals/text_editing/README.md) checks a targeted Markdown heading change. The [provider setup scenarios](../../tests/evals/luna_setup/README.md) render each live turn in both CLI display modes and save `compact.txt` and `full.txt` beside the transcript.

The eight `luna_setup` cases cover six provider and protocol combinations, a restart with a different default, and a deliberately wrong marker for the judge. Each session must read only `note.txt`, return its own marker and leave files unchanged. These tests use an isolated home and billable requests. See `tests/evals/README.md` for opt-in environment variables.

The [truncation scenarios](../../tests/evals/truncation/README.md) require the agent to continue past a cut grep or read output via the spill file or an offset read rather than answering from the partial output.

The live [background shell scenario](../../tests/evals/shell/README.md) requires a background worker, status/output containing READY and an explicit stop of the same task ID; metrics are run synchronously. An offline integration test proves a subagent's background server survives delegation and can be inspected and stopped by main through their shared ShellManager.

The [project-session scenario](../../tests/evals/project_sessions/README.md) gives an attachment and project file the same name, checks the edited output and original attachment separately, and includes an intentionally wrong report that the judge must reject.
