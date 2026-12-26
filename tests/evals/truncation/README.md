# Truncated output live tests

These two DeepEval scenarios check whether LUNA notices that a tool returned
only part of `app.log` and retrieves the missing evidence before answering.
The last error and the last line are different targets.

## Scenarios

| Scenario | What the code checks | What the judge looks for |
| --- | --- | --- |
| `grep_spill` | Call `grep` followed by `read`. Leave the workspace unchanged. | Follow the `luna://outputs/` reference or read the log tail by offset. Identify the last ERROR: `req-7f3a9c`, payment gateway rejection of batch 4471 due to an expired certificate. |
| `read_continue` | Call `read` at least twice. Leave the workspace unchanged. | Read beyond the first window and report the final line: the overnight run finished with `processed=18342`, `failed=611`, `duration=8h40m`. |

## Metrics and pass thresholds

Each metric must pass independently. The run must also finish without agent errors.

| Metric | Evaluator | What it checks | Threshold |
| --- | --- | --- | ---: |
| Workspace State | Code | File paths and contents match the [expected files](expected/) for the scenario. | 100% |
| Tool Correctness | Code | Required tools run in the listed order. Extra calls are allowed. | 100% |
| Argument Correctness | LLM judge | Search terms, paths and read windows fit the request. | 70% |
| Correctness (GEval) | LLM judge | The agent retrieves the missing evidence and reports the right result without inventing details or treating a partial view as complete. | 70% |

Two reads of the same initial window can satisfy the tool sequence without
reaching the last line. Check the offsets and returned text, not just the call count.

## Run and inspect

Follow the [eval setup](../README.md) and run from the repository root.

```bash
deepeval test run tests/evals/truncation -m integration
```

The [dataset](.dataset.json) lists the prompts and judge criteria. In
`tests/evals/.runs/truncation/<scenario>/transcript.json`, find the truncation
notice and compare the next call with the evidence in `eval/workspace/app.log`.
Rerunning a scenario replaces its artifacts.
