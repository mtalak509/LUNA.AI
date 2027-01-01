"""Opt-in provider reads and a restart across two model defaults."""

import json
import os
import shutil
from collections.abc import Iterator
from io import StringIO
from pathlib import Path

import pytest
from deepeval.dataset import EvaluationDataset, Golden
from deepeval.evaluate import assert_test
from deepeval.test_case import LLMTestCase, ToolCall
from deepeval.utils import get_or_create_event_loop
from rich.console import Console

from cli.render import TurnView
from core import config
from core.agent.base import StreamEvent
from core.agent.bootstrap import build_agent_factory, init_process
from core.agent.session import SessionManager
from core.config import ApiType, ModelBinding, ProviderId, SetupDraft
from tests.evals.config import eval_settings
from tests.evals.harness import ScenarioRunner
from tests.evals.metrics import (
    WorkspaceStateMetric,
    argument_correctness,
    judge,
    scenario_correctness,
    tool_trajectory,
)

HERE = Path(__file__).parent
RUNS = HERE.parent / ".runs" / HERE.name
dataset = EvaluationDataset()
dataset.add_goldens_from_json_file(file_path=str(HERE / ".dataset.json"))
READ, RESUME = (item for item in dataset.goldens if isinstance(item, Golden))


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setattr(config, "LUNA_HOME", tmp_path)
    settings = eval_settings()
    prefix = settings.provider.upper()
    monkeypatch.setenv(f"{prefix}_API_KEY", settings.api_key.get_secret_value())
    monkeypatch.setenv(f"{prefix}_BASE_URL", settings.connection().base_url)
    judge.cache_clear()
    (tmp_path / "config.toml").write_text('format = "luna.config.v2"\nenabled_tools = ["read"]\n')
    try:
        yield tmp_path
    finally:
        judge.cache_clear()


def _select(
    home: Path, provider: ProviderId, variable: str, protocol: ApiType | None = None
) -> ModelBinding:
    settings = eval_settings()
    if provider in ("openai", "openrouter") and provider != settings.provider:
        pytest.skip(f"Set EVAL_PROVIDER={provider} to enable this scenario")
    model = os.getenv(variable)
    if not model:
        pytest.skip(f"Set {variable} to enable this scenario")
    assert model.split("/")[-1] != settings.judge_model.split("/")[-1]
    draft = SetupDraft(config.load_settings(home))
    url = os.environ["OPENAI_COMPATIBLE_BASE_URL"] if provider == "openai_compatible" else None
    draft.edit(provider, url, protocol)
    if provider in ("ollama", "openai_compatible") and not os.getenv(f"{provider.upper()}_API_KEY"):
        draft.use_anonymous()
    else:
        draft.use_environment()
    draft.select_default(model)
    return config.require_default(config.save_settings(home, draft))


def _manager(home: Path) -> SessionManager:
    return SessionManager(home / "sessions", build_agent_factory(init_process(home)))


def _create(manager: SessionManager, golden: Golden, root: Path) -> str:
    shutil.rmtree(root, ignore_errors=True)
    project = root / "project"
    assert golden.additional_metadata
    shutil.copytree(HERE / "workspaces" / golden.additional_metadata["workspace"], project)
    session_id, _ = manager.create_session("standalone", project, decision_mode="accept_all")
    return session_id


def _marker_case(case: LLMTestCase) -> LLMTestCase:
    # GEval appends a space to each rendered field. Quote the original answer losslessly.
    case.input += "\n\nGrading format: Actual Output is a JSON string. Compare its decoded value."
    case.actual_output = json.dumps(case.actual_output, ensure_ascii=False)
    return case


def _check(manager: SessionManager, session_id: str, binding: ModelBinding, golden: Golden) -> None:
    entry = manager.catalog.read(session_id)
    assert entry.model_binding == binding
    session = manager.get_session(session_id)
    assert session is not None
    meta = golden.additional_metadata
    assert meta
    runner = ScenarioRunner(RUNS, HERE / "workspaces")
    compact = TurnView(Console(file=StringIO(), record=True, width=100))
    full = TurnView(Console(file=StringIO(), record=True, width=100), display="full")

    def observe(event: StreamEvent) -> None:
        compact.handle(event)
        full.handle(event)

    run = runner.run_session(
        golden, session, entry.root, entry.workspace, entry.workspace.parent, observe=observe
    )
    assert not run.errors, run.errors
    for view in (compact, full):
        view.stop()
        rendered = view.out.export_text()
        (run.artifacts / f"{view.display}.txt").write_text(rendered, encoding="utf-8")
        assert "● read" in rendered and run.final_text.strip() in rendered
        assert "note.txt" in rendered
        assert ("⎿" in rendered) == (view is full)
    trajectory = tool_trajectory()
    trajectory.should_exact_match = True
    expected = HERE / "expected" / meta["scenario"]
    assert_test(
        test_case=_marker_case(run.to_test_case(golden)),
        metrics=[
            WorkspaceStateMetric(run.workspace, expected),
            trajectory,
            argument_correctness(),
            scenario_correctness(meta["judge_criteria"]),
        ],
    )
    assert run.final_text.strip() == (expected / "note.txt").read_text().strip()


@pytest.mark.parametrize(
    "provider,protocol,variable",
    [
        ("openai", None, "EVAL_OPENAI_MODEL"),
        ("anthropic", None, "EVAL_ANTHROPIC_MODEL"),
        ("openrouter", None, "EVAL_OPENROUTER_MODEL"),
        ("ollama", None, "EVAL_OLLAMA_MODEL"),
        ("openai_compatible", "chat_completions", "EVAL_COMPATIBLE_CHAT_MODEL"),
        ("openai_compatible", "responses", "EVAL_COMPATIBLE_RESPONSES_MODEL"),
    ],
)
def test_read_with_bound_provider(
    home: Path, provider: ProviderId, protocol: ApiType | None, variable: str
) -> None:
    binding = _select(home, provider, variable, protocol)
    manager = _manager(home)
    try:
        session_id = _create(manager, READ, RUNS / "read" / provider / binding.api_type)
        _check(manager, session_id, binding, READ)
    finally:
        get_or_create_event_loop().run_until_complete(manager.close())


def test_resume_after_default_change(home: Path) -> None:
    manager = _manager(home)
    try:
        provider = eval_settings().provider
        first = _select(home, provider, f"EVAL_{provider.upper()}_MODEL")
        a = _create(manager, READ, RUNS / "resume" / "a")
        second = _select(home, provider, "EVAL_RESUME_MODEL")
        assert first != second
        b = _create(manager, RESUME, RUNS / "resume" / "b")
    finally:
        get_or_create_event_loop().run_until_complete(manager.close())
    restarted = _manager(home)
    try:
        _check(restarted, a, first, READ)
        _check(restarted, b, second, RESUME)
    finally:
        get_or_create_event_loop().run_until_complete(restarted.close())


def test_judge_rejects_other_session_marker(home: Path) -> None:
    assert RESUME.additional_metadata
    metric = scenario_correctness(RESUME.additional_metadata["judge_criteria"])
    metric.measure(
        _marker_case(
            LLMTestCase(
                input=RESUME.input,
                actual_output="MINT-3749",
                tools_called=[
                    ToolCall(name="read", input_parameters={"path": "note.txt"}, output="OAK-6520")
                ],
            )
        )
    )
    assert not metric.is_successful(), metric.reason
