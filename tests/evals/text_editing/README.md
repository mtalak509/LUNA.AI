# Text editing live tests

This DeepEval scenario checks whether LUNA can change one Markdown heading
without rewriting the whole file or touching unrelated text.

## Scenarios

| Scenario | What the code checks | What the judge looks for |
| --- | --- | --- |
| `rename_heading` | Call `edit`. In `release.md`, replace “Черновик” with “План релиза 0.2.0” and leave the rest of the workspace intact. | Use a targeted edit, not a full rewrite. Report only the heading change, without invented details or unnecessary questions. |

## Metrics and pass thresholds

Each metric must pass independently. The run must also finish without agent errors.

| Metric | Evaluator | What it checks | Threshold |
| --- | --- | --- | ---: |
| Workspace State | Code | File paths and contents match the [expected workspace](expected/rename_heading/). | 100% |
| Tool Correctness | Code | The tool sequence includes `edit`. Extra calls are allowed. | 100% |
| Argument Correctness | LLM judge | Tool arguments target the requested file and heading. | 70% |
| Correctness (GEval) | LLM judge | The method and final response meet the scenario criteria. | 70% |

A correct final file alone is not enough. Replacing the whole file with `write`
can produce the right text but fails the required `edit` check if no edit was made.

## Run and inspect

Follow the [eval setup](../README.md) and run from the repository root.

```bash
deepeval test run tests/evals/text_editing -m integration
```

See the [dataset](.dataset.json) for the prompt and judge criteria. Under
`tests/evals/.runs/text_editing/rename_heading/`, inspect `transcript.json`
for the actual tool calls and `eval/workspace/release.md` for the result.
Rerunning replaces these artifacts.
