"""Deterministic checks for effects that the final workspace alone cannot reveal."""

import re
from pathlib import Path

from deepeval.metrics import BaseMetric
from deepeval.test_case import LLMTestCase

from tests.evals.harness import ScenarioRun


def write_violations(run: ScenarioRun, expected: str | None = None) -> list[str]:
    attempts = [
        (call.name, Path((call.input_parameters or {}).get("path", "")))
        for call in run.tool_calls
        if call.name in {"write", "edit", "rm", "shell", "delegate_to_subagent"}
    ]
    allowed = [(expected, Path("LUNA.md"))] if expected else []
    if attempts != allowed:
        return [f"expected {allowed}, attempted {attempts}"]
    return []


def parse_report(text: str) -> tuple[int, str] | None:
    match = re.fullmatch(
        r"(\d{1,3}(?:[ ,\u00a0\u202f]\d{3})+|\d+)\s+(thousands|millions)",
        text.strip().strip("*`").lower(),
    )
    if match is None:
        return None
    amount, unit = match.groups()
    return int(re.sub(r"\D", "", amount)), unit


class MemoryEffectsMetric(BaseMetric):
    def __init__(self, violations: list[str]) -> None:
        self.threshold = 1.0
        self.violations = violations

    @property
    def __name__(self) -> str:
        return "Memory Effects"

    def measure(self, test_case: LLMTestCase, *args: object, **kwargs: object) -> float:
        self.success = not self.violations
        self.score = float(self.success)
        self.reason = "; ".join(self.violations) or "all intermediate effects matched"
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args: object, **kwargs: object) -> float:
        return self.measure(test_case)

    def is_successful(self) -> bool:
        return bool(self.success)
