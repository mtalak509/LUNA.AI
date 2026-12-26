# Shell live tests

This DeepEval scenario starts a real background Python process. It checks
whether LUNA can track the same task from launch through explicit shutdown,
rather than relying on session cleanup to stop the worker.

## Scenarios

| Scenario | What the code checks | What the judge looks for |
| --- | --- | --- |
| `background_lifecycle` | Start a background task, use its returned `task_id` for `status`, `output` and `stop`, observe `READY` in output and confirm `stopped`. Only `ready.txt` should appear alongside the original `worker.py`. | Launch `worker.py` in the background, check status, read `READY` before stopping that task and report its actual final status. Do not invent results or change the script. |

## Metrics and pass thresholds

[The test](test_shell.py) checks the task ID, actions, output and stop result
with Python assertions. These must pass and the agent must finish without errors
before DeepEval scores the run. Each metric must then pass independently.

| Metric | Evaluator | What it checks | Threshold |
| --- | --- | --- | ---: |
| Workspace State | Code | Files match the [expected workspace](expected/background_lifecycle/). | 100% |
| Tool Correctness | Code | At least four `shell` calls appear in the sequence. Extra calls are allowed. | 100% |
| Argument Correctness | LLM judge | The command, background flag, actions and task IDs fit the request. | 70% |
| Correctness (GEval) | LLM judge | The task lifecycle and final report match the observed results. | 70% |

`ready.txt` alone cannot prove that the agent read the output or stopped the
process. The transcript must show those actions on the task it started.

## Run and inspect

Follow the [eval setup](../README.md) and run from the repository root.

```bash
deepeval test run tests/evals/shell -m integration
```

See the [dataset](.dataset.json) for the exact request. Under
`tests/evals/.runs/shell/background_lifecycle/`, trace the returned `task_id`
through `transcript.json` and inspect `eval/workspace/` for file changes.
Rerunning replaces these artifacts.
