# Project sessions live tests

This DeepEval scenario gives LUNA two files named `report.txt`: a session
attachment and a file in an external project. Only the attachment is the source.
The result belongs in the project, and both originals must survive unchanged.

## Scenarios

| Scenario | What the code checks | What the judge looks for |
| --- | --- | --- |
| `edit_attachment` | Call `read` then `write`. Save `revised.txt` with `Status: approved` instead of `Status: draft`, preserving the other lines and final newline. Keep both originals unchanged. | The response names the saved file and describes the status change accurately. |
| Negative control: `test_judge_rejects_incorrect_attachment_report` | Score a deliberately incorrect answer without running the agent. The test fails if the judge accepts it. | Reject a claim that the original lost its Owner line and no separate file was created. |

## Metrics and pass thresholds

The live run must finish without agent errors and pass every metric independently.

| Metric | Evaluator | What it checks | Threshold |
| --- | --- | --- | ---: |
| Workspace State | Code | The external project matches the [expected files](expected/edit_attachment/), including the original project report and revised copy. | 100% |
| Attachment State | Code | The session attachments still match the [originals](attachments/reports/). | 100% |
| Tool Correctness | Code | `read` precedes `write`. Extra calls are allowed. | 100% |
| Argument Correctness | LLM judge | The calls use the attachment as input and the project as destination. | 70% |
| Correctness (GEval) | LLM judge | The report identifies the saved file and requested edit. | 70% |

The negative control uses only Correctness and must score **below 70%**.

## Run and inspect

Follow the [eval setup](../README.md) and run from the repository root.

```bash
deepeval test run tests/evals/project_sessions -m integration
```

Compare the [dataset](.dataset.json) with `transcript.json` under
`tests/evals/.runs/project_sessions/edit_attachment/`. Check `project/revised.txt`
against `eval/attachments/report.txt`, not `project/report.txt`. Rerunning the
scenario replaces these artifacts.
