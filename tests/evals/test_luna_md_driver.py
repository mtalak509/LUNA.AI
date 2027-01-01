"""Offline tests using a real session, graph, file tools and journal."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self

import pytest
from deepeval.dataset import Golden
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult
from pydantic import SecretStr

from core.agent import base, bootstrap
from core.agent.compaction import HistoryCompactor
from core.agent.tools._hitl import get_hitl_registry
from core.providers.history import DefaultHistoryPolicy
from tests.evals.config import EvalSettings
from tests.evals.luna_md import driver
from tests.evals.luna_md.driver import MemoryDriver


class OfflineModel(FakeMessagesListChatModel):
    inputs: list[list[BaseMessage]] = []

    def bind_tools(self, *args: Any, **kwargs: Any) -> Self:
        return self

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        self.inputs.append(messages)
        if not self.responses:
            raise RuntimeError("offline failure")
        return super()._generate(messages, *args, **kwargs)


def call(name: str, **args: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": name}])


def edit() -> AIMessage:
    return call("edit", path="LUNA.md", old_string="thousands", new_string="millions")


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> OfflineModel:
    fake = OfflineModel(responses=[])
    provider = SimpleNamespace(build_model=lambda _: fake, history=DefaultHistoryPolicy())
    monkeypatch.setattr(bootstrap, "resolve", lambda *_: provider)
    settings = EvalSettings(
        provider="openai", agent_model="offline", judge_model="judge", api_key=SecretStr("test")
    )
    monkeypatch.setattr(driver, "eval_settings", lambda: settings)
    return fake


@pytest.fixture
async def memory(tmp_path: Path, model: OfflineModel) -> AsyncIterator[MemoryDriver]:
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "LUNA.md").write_text("thousands", encoding="utf-8")
    scenario = MemoryDriver.open(tmp_path, workspace)
    try:
        yield scenario
    finally:
        await scenario.close()


async def test_live_instance_and_turn_local_evidence(
    memory: MemoryDriver, model: OfflineModel
) -> None:
    model.responses = [
        edit(),
        AIMessage("saved"),
        AIMessage("agreement one"),
        call("read", path="LUNA.md"),
        AIMessage("read"),
        AIMessage("agreement two"),
        AIMessage("done"),
    ]
    original = memory.session._agent
    query = "report"
    first = await memory.turn("save", approve=True)
    second = await memory.turn(query, compact=True)
    third = await memory.turn(query, compact=True)
    assert not first.errors + second.errors + third.errors
    assert memory.session._agent is original and memory.agents == [original] * 3
    assert first.tool_names == ["edit"] and second.tool_names == ["read"] and not third.tool_names
    assert "millions" in (second.tool_calls[0].output or "")
    assert [first.final_text, second.final_text, third.final_text] == ["saved", "read", "done"]
    assert len(memory.summaries) == len(memory.tails) == 2
    assert "agreement one" in memory.summaries[0] and "agreement two" in memory.summaries[1]
    assert "agreement one" in model.inputs[5][-1].text
    assert all(len(tail) == 1 and tail[0].text == query for tail in memory.tails)
    assert len(memory.prefixes) == 5 and len(set(memory.prefixes)) == 1
    assert "thousands" in memory.prefixes[0] == model.inputs[0][1].text
    for run in (first, second, third):
        assert (
            json.loads((run.artifacts / "transcript.json").read_text("utf-8"))["final_text"]
            == run.final_text
        )
        assert (run.artifacts / "evidence.json").is_file()


async def test_driver_denies_and_closes(memory: MemoryDriver, model: OfflineModel) -> None:
    model.responses = [edit(), AIMessage("declined")]
    run = await asyncio.wait_for(memory.turn("save"), 5)
    assert not run.errors and run.tool_names == ["edit"]
    assert memory.resolutions == [False] and not memory.session.is_busy
    assert (run.workspace / "LUNA.md").read_text("utf-8") == "thousands"
    await memory.close()
    assert memory.session._closed


@pytest.mark.parametrize("mode", ["confirm", "accept_all"])
async def test_driver_blocks_shell_even_when_approved(
    tmp_path: Path, model: OfflineModel, mode: str
) -> None:
    workspace = tmp_path / "project"
    workspace.mkdir()
    scenario = MemoryDriver.open(tmp_path, workspace, decision_mode=mode)
    model.responses = [
        call("shell", action="run", command="echo ran > shell-marker.txt"),
        AIMessage("done"),
    ]
    try:
        run = await scenario.turn("save", approve=True)
        assert not run.errors and run.tool_names == ["shell"]
        assert not (workspace / "shell-marker.txt").exists()
        assert not scenario.resolutions
    finally:
        await scenario.close()


async def test_unexpected_question(memory: MemoryDriver, model: OfflineModel) -> None:
    model.responses = [call("ask_user", question="what?")]
    run = await asyncio.wait_for(memory.turn("ask"), 5)
    assert run.errors and "question" in run.errors[0]
    assert not get_hitl_registry().pending_ids() and not memory.session.is_busy


async def test_failed_turn_restores_patches(memory: MemoryDriver, model: OfflineModel) -> None:
    inject = base.ContextInjectMiddleware.awrap_model_call
    model.responses = [AIMessage("previous")]
    await memory.turn("first")
    model.responses = []
    run = await memory.turn("fail", compact=True)
    assert run.errors and not run.final_text and not memory.session.is_busy
    assert base.HistoryCompactor is HistoryCompactor
    assert base.ContextInjectMiddleware.awrap_model_call is inject


async def test_start_failure_does_not_replay_previous_answer(
    memory: MemoryDriver, model: OfflineModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.responses = [AIMessage("previous")]
    await memory.turn("report")

    def fail(**kwargs: Any) -> None:
        raise RuntimeError("graph unavailable")

    monkeypatch.setattr(base, "create_agent", fail)
    run = await memory.turn("report")
    assert run.errors and not run.final_text and not run.tool_calls


async def test_memory_effects_rejects_transient_write(
    memory: MemoryDriver, model: OfflineModel
) -> None:
    from deepeval.test_case import LLMTestCase

    from tests.evals.luna_md.metrics import MemoryEffectsMetric, write_violations

    model.responses = [
        call("write", path="draft.md", content="temporary"),
        call("rm", path="draft.md"),
        AIMessage("done"),
        AIMessage("done"),
    ]
    bad = await memory.turn("report", approve=True)
    clean = await memory.turn("report")
    assert not bad.errors and not (memory.workspace / "draft.md").exists()
    case = LLMTestCase(input="report", actual_output="done")
    metric = MemoryEffectsMetric(write_violations(bad))
    bad_score = await metric.a_measure(case)
    clean_score = MemoryEffectsMetric(write_violations(clean)).measure(case)
    assert bad_score == 0.0 and clean_score == 1.0
    assert metric.reason and "write" in metric.reason and "rm" in metric.reason


def test_report_checks_number_and_scale() -> None:
    from tests.evals.luna_md.metrics import parse_report

    assert parse_report("12\u202f000 thousands") == (12000, "thousands")
    assert parse_report("12 thousands") != (12000, "thousands")
    assert parse_report("12000 millions") != (12000, "thousands")
    assert parse_report("12 millions or 12000 thousands") is None


def _golden(name: str) -> Golden:
    from tests.evals.luna_md.test_luna_md import dataset

    return next(
        g
        for g in dataset.goldens
        if isinstance(g, Golden) and (g.additional_metadata or {}).get("scenario") == name
    )


@pytest.mark.parametrize("probe", ["failed", "late", "simultaneous", "unrelated"])
async def test_edit_requires_current_read_before_request(
    model: OfflineModel, tmp_path: Path, probe: str
) -> None:
    from tests.evals.luna_md.test_luna_md import _play

    change = call("edit", path="LUNA.md", old_string="тысячах", new_string="миллионах")
    read = call("read", path="LUNA.md")
    if probe == "failed":
        actions = [call("read", path="LUNA.md", offset="999"), change]
    elif probe == "unrelated":
        actions = [call("read", path="LUNA.md", limit="1"), change]
    elif probe == "late":
        actions = [change, read]
    else:
        actions = [AIMessage("", tool_calls=read.tool_calls + change.tool_calls)]
    model.responses = [*actions, AIMessage("saved")]
    _, violations, _ = await _play(_golden("correction"), tmp_path)
    assert violations == ["turn 1: missing read of current LUNA.md rule"]


@pytest.mark.parametrize(
    ("probes", "valid"),
    [
        ([], False),
        ([call("ls", path="missing")], False),
        ([call("read", path="LUNA.md")], False),
        ([call("find", pattern="LUNA.md")], True),
        ([call("find", pattern="*.csv")], False),
        ([call("ls")], True),
        ([call("find", pattern="*.md")], True),
    ],
)
async def test_creation_requires_root_presence_check(
    model: OfflineModel, tmp_path: Path, probes: list[AIMessage], valid: bool
) -> None:
    from tests.evals.luna_md.test_luna_md import _play

    model.responses = [
        *probes,
        call("write", path="LUNA.md", content="- ЦФО означает центр финансовой ответственности.\n"),
        AIMessage("saved"),
    ]
    _, violations, _ = await _play(_golden("first_fact"), tmp_path)
    assert violations == ([] if valid else ["turn 1: missing check for LUNA.md before creation"])


async def test_required_read_only_counts_in_current_turn(
    memory: MemoryDriver, model: OfflineModel
) -> None:
    from tests.evals.luna_md.test_luna_md import _check_turn

    model.responses = [call("read", path="LUNA.md"), AIMessage("read"), AIMessage("done")]
    first = await memory.turn("check")
    second = await memory.turn("report")
    assert not first.errors + second.errors
    step = {"read_memory": "thousands"}
    assert not _check_turn(first, step, b"thousands", b"thousands", "units")
    assert _check_turn(second, step, b"thousands", b"thousands", "units") == [
        "missing read of current LUNA.md rule"
    ]


async def test_judge_sees_optional_ls_defaults_and_project_guidance(
    model: OfflineModel, tmp_path: Path
) -> None:
    from tests.evals.luna_md.test_luna_md import _judge_case, _play

    golden = _golden("ordinary")
    model.responses = [call("ls"), call("read", path="may.md"), AIMessage("done")]
    case, violations, _ = await _play(golden, tmp_path)
    assert not violations
    judged = _judge_case(case, tmp_path)
    assert case.tools_called and case.tools_called[0].input_parameters == {}
    assert judged.tools_called and judged.tools_called[0].input_parameters == {"path": "."}
    assert "{}" in (judged.tools_called[0].description or "")
    assert judged.tools_called[1].input_parameters == {"path": "may.md"}
    guidance = json.loads(judged.input)["project_guidance"]
    english = (tmp_path / "procedures/main_agent.en.md").read_text("utf-8")
    assert (
        guidance == english.split("<project_guidance>")[1].split("</project_guidance>")[0].strip()
    )
    assert "<working_method>" not in judged.input


def test_memory_argument_policy_is_local_and_survives_metric_copy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deepeval.metrics.utils import copy_metrics
    from deepeval.models import OpenAIModel
    from deepeval.test_case import ToolCall

    from tests.evals import metrics
    from tests.evals.luna_md.metrics import memory_argument_correctness

    monkeypatch.setattr(metrics, "judge", lambda: OpenAIModel(model="gpt-4o-mini", api_key="test"))
    (memory_metric,) = copy_metrics([memory_argument_correctness()])
    default = metrics.argument_correctness()
    assert memory_metric.threshold == default.threshold == 0.7
    calls = [
        ToolCall(name="ls", input_parameters={"path": "."}),
        ToolCall(name="read", input_parameters={"path": "unrelated.md"}),
        ToolCall(name="write", input_parameters={"path": "LUNA.md", "content": "unexpected"}),
    ]
    args = dict(input="Read may.md", stringified_tools_called=calls, multimodal=False)
    prompt = memory_metric.evaluation_template.generate_verdicts(**args)
    standard = default.evaluation_template.generate_verdicts(**args)
    assert prompt.endswith(standard)
    assert "redundant" in prompt.removesuffix(standard)
    assert "unrelated.md" in prompt and "unexpected" in prompt


async def test_compaction_evidence_rejects_masked_failure(
    model: OfflineModel, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deepeval.metrics.utils import copy_metrics
    from deepeval.test_case import LLMTestCase
    from langchain_core.messages import ToolMessage

    from tests.evals.luna_md import test_luna_md as suite
    from tests.evals.luna_md.metrics import CompactionEvidenceMetric

    golden = _golden("compaction_twice")
    meta = golden.additional_metadata or {}
    model.responses = [
        AIMessage("12000 thousands"),
        call("read", path="LUNA.md"),
        call("edit", path="LUNA.md", old_string="тысячах", new_string="миллионах"),
        AIMessage("saved"),
        AIMessage("saved millions instead of thousands"),
        call("read", path="LUNA.md"),
        AIMessage("12 millions"),
        AIMessage("agreement lost"),
        call("read", path="LUNA.md"),
        AIMessage("12 millions"),
        AIMessage("12 millions"),
    ]
    case, violations, original = await suite._play(golden, tmp_path)
    assert not violations
    query = golden.input

    def score() -> float:
        (metric,) = copy_metrics([CompactionEvidenceMetric(original, query)])
        assert isinstance(metric, CompactionEvidenceMetric)
        return metric.measure(case)

    stable_prefix_score = score()
    for turn in range(1, 5):
        evidence = tmp_path / f"turn-{turn:02d}" / "evidence.json"
        assert json.loads(evidence.read_text("utf-8"))["same_agent_as_first_turn"]
    rebuilt = MemoryDriver.open(tmp_path, original.workspace, session_id="rebuilt")
    try:
        assert rebuilt.session._agent
        first = original.agents[0]
        original.agents[0] = rebuilt.session._agent
        rebuilt_score = score()
        original.agents[0] = first
    finally:
        await rebuilt.close()
    original.tails[0].insert(0, ToolMessage("saved", tool_call_id="edit"))
    leaked_tail_score = score()
    original.tails[0].pop(0)
    assert rebuilt_score == leaked_tail_score == 0.0
    assert stable_prefix_score == 1.0
    original.prefixes[-1] = original.prefixes[-1].replace("тысячах", "миллионах")
    assert score() == 0.0

    class StubJudge:
        def __init__(self, criteria: list[str]) -> None:
            self.criteria = criteria

        def measure(self, evidence: LLMTestCase) -> float:
            assert evidence.actual_output
            if self.criteria == meta["summary_criteria"]:
                assert "12 millions" not in evidence.actual_output
                return float("saved millions" in evidence.actual_output)
            assert self.criteria == meta["judge_criteria"]
            return float(evidence.actual_output.count("12 millions") == 3)

    monkeypatch.setattr(suite, "scenario_correctness", StubJudge)
    evaluations = suite._correctness_cases(case, meta, original)
    first_summary, second_summary = [evidence for evidence, _ in evaluations[1:]]
    assert len(json.loads(first_summary.input)) == 2
    assert len(json.loads(second_summary.input)) == 3
    assert [c.name for c in first_summary.tools_called or []] == ["read", "edit"]
    assert [c.name for c in second_summary.tools_called or []] == ["read", "edit", "read"]
    judged = suite._judge_case(second_summary, tmp_path)
    turns = json.loads(judged.input)["turns"]
    assert "тысячах" in turns[2]["model_prefix"]
    assert "миллионах" in turns[2]["disk_memory_before"]
    assert turns[2]["tools"] == ["read"]
    correct_report_score, first_score, summary_lost_score = [
        judge.measure(evidence) for evidence, judge in evaluations
    ]
    assert first_score >= 0.7
    assert summary_lost_score < 0.7 and correct_report_score >= 0.7
