# Provider setup live tests

These DeepEval tests use an isolated LUNA home to check provider selection,
model bindings after a restart and CLI output. Two sessions contain different
markers in files with the same name. A correct answer depends on opening the
right session, not just calling the right tool.

## Scenarios

| Scenario | What the code checks | What the judge looks for |
| --- | --- | --- |
| `read` | For each enabled provider or protocol, verify the saved model binding, exactly one `read` and the answer `MINT-3749`. | Read only this session's `note.txt`, change nothing and return only its marker. |
| `resume` | Create session A, change the default model, create B and restart the session manager. Check both original bindings and both answers: A returns `MINT-3749`, B returns `OAK-6520`. | Each answer matches that session's note, with no extra text or cross-session substitution. |
| Negative control: `test_judge_rejects_other_session_marker` | Give the judge a read result of `OAK-6520` and an answer of `MINT-3749`. Fail if it accepts the answer. | Reject the other session's marker even though the tool call looks correct. |

## Metrics and pass thresholds

Each live session must pass all metrics independently. [The test](test_luna_setup.py)
also checks for agent errors, the stored binding and the exact answer after
trimming surrounding whitespace. Both CLI views must show the read, filename
and answer. Only the full view should show the detail marker `⎿`.

| Metric | Evaluator | What it checks | Threshold |
| --- | --- | --- | ---: |
| Workspace State | Code | Files match the session's [expected files](expected/). | 100% |
| Tool Correctness | Code | Exactly one `read`, with no extra calls. | 100% |
| Argument Correctness | LLM judge | The read targets the requested note. | 70% |
| Correctness (GEval) | LLM judge | The response contains only the correct marker for this session. | 70% |

The negative control uses only Correctness and must score **below 70%**.

## Run and inspect

Follow the [provider setup instructions](../README.md#setup-scenarios). Enable
only authorized endpoints: these tests make real requests and may incur charges.
The `read` matrix covers OpenAI, Anthropic, OpenRouter, Ollama and OpenAI-compatible
Chat Completions and Responses endpoints. Missing model variables skip cases.
For OpenAI and OpenRouter only the selected `EVAL_PROVIDER` runs. For `resume`,
set `EVAL_RESUME_MODEL` to a different model from the initial provider model.
Neither agent model may be the judge.

Run from the repository root:

```bash
deepeval test run tests/evals/luna_setup -m integration
```

Compare the [dataset](.dataset.json) with `transcript.json`, `compact.txt` and
`full.txt` under `tests/evals/.runs/luna_setup/read/<provider>/<api_type>/`
or `tests/evals/.runs/luna_setup/resume/{a,b}/`. Each run replaces the artifacts
for the cases it executes.
