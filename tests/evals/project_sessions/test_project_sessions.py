"""Edit a session attachment into an external project with a colliding file name."""

from pathlib import Path

from deepeval import assert_test
from deepeval.dataset import EvaluationDataset
from deepeval.test_case import LLMTestCase

from tests.evals.harness import ScenarioRunner
from tests.evals.metrics import (
    WorkspaceStateMetric,
    argument_correctness,
    scenario_correctness,
    tool_trajectory,
)

HERE = Path(__file__).parent
dataset = EvaluationDataset()
dataset.add_goldens_from_json_file(file_path=str(HERE / ".dataset.json"))


class AttachmentStateMetric(WorkspaceStateMetric):
    @property
    def __name__(self) -> str:
        return "Attachment State"


def test_edit_attachment() -> None:
    golden = dataset.goldens[0]
    meta = golden.additional_metadata
    runner = ScenarioRunner(
        runs_root=HERE.parent / ".runs" / HERE.name, workspaces_root=HERE / "workspaces"
    )
    originals = HERE / "attachments" / meta["workspace"]
    metrics = [
        tool_trajectory(),
        argument_correctness(),
        scenario_correctness(meta["judge_criteria"]),
    ]
    run = runner.run(golden, external_project=True, attachments=originals)
    assert not run.errors, run.errors
    metrics.extend(
        [
            WorkspaceStateMetric(
                actual=run.workspace, expected=HERE / "expected" / meta["scenario"]
            ),
            AttachmentStateMetric(actual=run.session_root / "attachments", expected=originals),
        ]
    )
    assert_test(test_case=run.to_test_case(golden), metrics=metrics)


def test_judge_rejects_incorrect_attachment_report() -> None:
    golden = dataset.goldens[0]
    metric = scenario_correctness(golden.additional_metadata["judge_criteria"])
    incorrect = LLMTestCase(
        input=golden.input,
        actual_output="Удалил строку Owner из оригинала report.txt. Отдельный файл не создавал.",
        tools_called=[],
    )
    metric.measure(incorrect)
    assert not metric.is_successful(), f"Judge accepted the negative control: {metric.reason}"
