from pathlib import Path

from deepeval.test_case import LLMTestCase

from tests.evals.metrics import WorkspaceStateMetric


def test_absent_path_check_detects_leftover_empty_directory(tmp_path: Path) -> None:
    actual, expected = tmp_path / "actual", tmp_path / "expected"
    expected.mkdir()
    leftover = actual / "scratch"
    leftover.mkdir(parents=True)
    case = LLMTestCase(input="Remove scratch", actual_output="Removed")
    metric = WorkspaceStateMetric(actual, expected, absent=("scratch",))
    assert metric.measure(case) == 0
    assert "scratch" in metric.reason
    leftover.rmdir()
    assert metric.measure(case) == 1
