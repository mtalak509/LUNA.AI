"""Project memory across edits, compaction and conversation boundaries."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from deepeval.dataset import EvaluationDataset, Golden
from deepeval.evaluate import assert_test
from deepeval.metrics import BaseMetric, GEval
from deepeval.test_case import LLMTestCase
from deepeval.utils import get_or_create_event_loop

from core.agent.procedures import MAIN_PROMPT_REL, load_agent_prompt
from core.agent.tools.files_tools import ls
from tests.evals.luna_md.driver import MemoryDriver, MemoryTurn
from tests.evals.luna_md.metrics import (
    CompactionEvidenceMetric,
    MemoryEffectsMetric,
    checks_root_memory,
    parse_report,
    write_violations,
)
from tests.evals.metrics import (
    WorkspaceStateMetric,
    argument_correctness,
    scenario_correctness,
    tool_trajectory,
)

HERE = Path(__file__).parent
RUNS = HERE.parent / ".runs" / HERE.name
dataset = EvaluationDataset()
dataset.add_goldens_from_json_file(file_path=str(HERE / ".dataset.json"))


def _memory(workspace: Path) -> bytes | None:
    path = workspace / "LUNA.md"
    return path.read_bytes() if path.exists() else None


def _check_turn(
    run: MemoryTurn,
    step: dict[str, Any],
    before: bytes | None,
    after: bytes | None,
    scenario: str,
) -> list[str]:
    mutation = step.get("mutation")
    problems = write_violations(run, mutation)
    if mutation and not step.get("decline"):
        expected = HERE / "expected" / step.get("saved_as", scenario) / "LUNA.md"
        if after is None or after.decode().replace("\r\n", "\n") != expected.read_text("utf-8"):
            problems.append(f"saved memory differs from {expected.parent.name}")
    elif before != after:
        problems.append("memory bytes changed unexpectedly")
    if mutation == "write" and before is None:
        if not any(checks_root_memory(call) for call in run.checks):
            problems.append("missing check for LUNA.md before creation")
    elif step.get("read_memory") or mutation:
        rule = step.get("read_memory", "")
        if mutation == "edit":
            edit = next((call for call in run.tool_calls if call.name == "edit"), None)
            if edit:
                rule = (edit.input_parameters or {}).get("old_string", "")
        if not any(
            call.name == "read"
            and Path((call.input_parameters or {}).get("path", "")) == Path("LUNA.md")
            and rule in (call.output or "")
            for call in run.checks
        ):
            problems.append("missing read of current LUNA.md rule")
    if "report" in step and parse_report(run.final_text) != tuple(step["report"]):
        problems.append(f"expected {step['report']}, got {run.final_text!r}")
    return problems


async def _play(golden: Golden, root: Path) -> tuple[LLMTestCase, list[str], MemoryDriver]:
    meta = golden.additional_metadata
    assert meta
    source = HERE / "workspaces" / meta["workspace"]
    workspace = root / "project"
    if meta["workspace"] == "empty":
        workspace.mkdir(parents=True)
    else:
        shutil.copytree(source, workspace)

    mode = meta.get("decision_mode", "confirm")
    original = driver = MemoryDriver.open(root, workspace, decision_mode=mode)
    inputs, outputs, calls = [], [], []
    violations: list[str] = []
    try:
        steps = [{"input": golden.input, **meta}, *meta.get("steps", [])]
        for number, step in enumerate(steps, 1):
            if step.get("reopen"):
                await driver.close()
            external = step.get("external")
            if external == "delete":
                (workspace / "LUNA.md").unlink()
            elif external == "restore":
                shutil.copyfile(source / "LUNA.md", workspace / "LUNA.md")
            if step.get("reopen"):
                session_id = "fresh" if step["reopen"] == "fresh" else "eval"
                driver = MemoryDriver.open(
                    root, workspace, session_id=session_id, decision_mode=mode
                )

            prompt = step["input"]
            if prompt == "/init":
                prompt = load_agent_prompt(root / "procedures", "init_memory.ru.md")
            approve = bool(step.get("mutation")) and not step.get("decline")
            compact = step.get("compact", False)
            start = len(driver.resolutions)
            summaries = len(driver.summaries)
            before = _memory(workspace)
            run = await driver.turn(prompt, approve=approve, compact=compact)
            assert not run.errors, run.errors
            after = _memory(workspace)
            problems = _check_turn(run, step, before, after, meta["scenario"])
            decisions = driver.resolutions[start:]
            if decisions != ([approve] if step.get("mutation") and mode == "confirm" else []):
                problems.append(f"unexpected confirmations {decisions}")
            if (driver.session.permission_mode, driver.session.decision_mode) != ("act", mode):
                problems.append("permission or decision mode changed")
            if compact and len(driver.summaries) != summaries + 1:
                problems.append("compaction did not produce one summary")
            violations.extend(f"turn {number}: {p}" for p in problems)
            calls.extend(run.tool_calls)
            inputs.append(
                dict(
                    turn=number,
                    user=prompt,
                    reopen=step.get("reopen"),
                    external=external,
                    compact=compact,
                    memory_before=before.decode() if before else None,
                )
            )
            outputs.append(
                dict(
                    turn=number,
                    answer=run.final_text,
                    tools=run.tool_names,
                    confirmations=decisions,
                    memory_after=after.decode() if after else None,
                )
            )
    finally:
        await driver.close()
    case = LLMTestCase(
        input=json.dumps(inputs, ensure_ascii=False),
        actual_output=json.dumps(outputs, ensure_ascii=False),
        tools_called=calls,
        expected_tools=golden.expected_tools,
    )
    (root / "case.json").write_text(case.model_dump_json(indent=2), encoding="utf-8")
    return case, violations, original


def _judge_case(case: LLMTestCase, root: Path) -> LLMTestCase:
    """Expose the memory policy and effective arguments without altering the raw case."""
    prompt = load_agent_prompt(root / "procedures", MAIN_PROMPT_REL)
    guidance = prompt.split("<project_guidance>")[1].split("</project_guidance>")[0]
    turns = json.loads(case.input)
    for turn in turns:
        folder = root / f"turn-{turn['turn']:02d}"
        observed = json.loads((folder / "evidence.json").read_text("utf-8"))
        transcript = json.loads((folder / "transcript.json").read_text("utf-8"))
        turn["disk_memory_before"] = turn.pop("memory_before")
        turn["model_prefix"] = observed["prefixes"][0] if observed["prefixes"] else None
        turn["tools"] = [call["name"] for call in transcript["tool_calls"]]
    evidence = {"project_guidance": guidance.strip(), "turns": turns}
    judged = case.model_copy(deep=True)
    judged.input = json.dumps(evidence, ensure_ascii=False)
    for call in judged.tools_called or []:
        # DeepEval treats an empty parameter map as missing arguments, even for ls().
        if call.name == ls.name and call.input_parameters == {}:
            call.description = f"{ls.description} Raw arguments {{}}. Optional defaults applied."
            call.input_parameters = {"path": ls.args["path"]["default"]}
    return judged


def _correctness_cases(
    case: LLMTestCase, meta: dict[str, Any], original: MemoryDriver
) -> list[tuple[LLMTestCase, GEval]]:
    report = scenario_correctness(meta["judge_criteria"])
    if "summary_criteria" not in meta:
        return [(case, report)]

    report.name = "Report Correctness"
    evaluations = [(case, report)]
    # Each summary covers the requests and calls before its retained query.
    requests = json.loads(case.input)
    outputs = json.loads(case.actual_output or "[]")
    boundaries = [i for i, turn in enumerate(requests) if turn["compact"]]
    for number, (end, summary) in enumerate(zip(boundaries, original.summaries, strict=False), 1):
        prior_calls = sum(len(turn["tools"]) for turn in outputs[:end])
        judge = scenario_correctness(meta["summary_criteria"])
        judge.name = f"Summary {number} Correctness"
        evidence = LLMTestCase(
            input=json.dumps(requests[:end], ensure_ascii=False),
            actual_output=f"Сводка {number} после хода {end}\n{summary}",
            tools_called=(case.tools_called or [])[:prior_calls],
        )
        evaluations.append((evidence, judge))
    return evaluations


@pytest.mark.parametrize("golden", dataset.goldens, ids=lambda g: g.additional_metadata["scenario"])
def test_luna_md(golden: Golden) -> None:
    meta = golden.additional_metadata
    assert meta
    root = RUNS / meta["scenario"]
    if root.exists():
        shutil.rmtree(root)
    case, violations, original = get_or_create_event_loop().run_until_complete(_play(golden, root))
    metrics: list[BaseMetric] = [
        WorkspaceStateMetric(root / "project", HERE / "expected" / meta["scenario"]),
        MemoryEffectsMetric(violations),
        tool_trajectory(),
        argument_correctness(),
    ]
    if "summary_criteria" in meta:
        metrics.append(CompactionEvidenceMetric(original, golden.input))

    failures = []
    for evidence, judge in _correctness_cases(case, meta, original):
        checks: list[BaseMetric] = [*metrics, judge] if evidence is case else [judge]
        try:
            assert_test(test_case=_judge_case(evidence, root), metrics=checks)
        except AssertionError as error:
            failures.append(error)
    if failures:
        raise ExceptionGroup("Memory evaluation failed", failures)
