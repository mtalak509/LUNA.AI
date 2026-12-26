"""Project memory checks and argument evaluation policy."""

import re
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from typing import Any

from deepeval.metrics import ArgumentCorrectnessMetric, BaseMetric
from deepeval.metrics.argument_correctness import ArgumentCorrectnessTemplate
from deepeval.test_case import LLMTestCase, ToolCall
from langchain_core.messages import HumanMessage

from tests.evals.harness import ScenarioRun
from tests.evals.luna_md.driver import MemoryDriver
from tests.evals.metrics import argument_correctness


class _MemoryArgumentTemplate(ArgumentCorrectnessTemplate):
    @staticmethod
    def generate_verdicts(**kwargs: Any) -> str:
        return (
            "Evaluate argument correctness independently of efficiency. Accept a redundant "
            "ls, find or read if its arguments are valid and scoped to locating or checking "
            "the requested file or relevant project memory. A missing LUNA.md is a valid "
            "result of a presence check. Respect explicit restrictions on access. Reject "
            "unrelated targets, invalid arguments and unauthorized changes.\n\n"
            + ArgumentCorrectnessTemplate.generate_verdicts(**kwargs)
        )


def memory_argument_correctness() -> ArgumentCorrectnessMetric:
    metric = argument_correctness()
    metric.evaluation_template = _MemoryArgumentTemplate
    return metric


def checks_root_memory(call: ToolCall) -> bool:
    """A root listing or a glob covering the root file establishes presence."""
    args = call.input_parameters or {}
    if Path(args.get("path", ".")) != Path("."):
        return False
    if call.name == "ls":
        return True
    if call.name == "find":
        parts = PurePosixPath(args["pattern"]).parts
        return all(p == "**" for p in parts[:-1]) and fnmatch("LUNA.md", parts[-1])
    return False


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


class _EvidenceMetric(BaseMetric):
    threshold = 1.0
    violations: list[str]

    def measure(self, test_case: LLMTestCase, *args: object, **kwargs: object) -> float:
        self.success = not self.violations
        self.score = float(self.success)
        self.reason = "; ".join(self.violations) or "all intermediate effects matched"
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args: object, **kwargs: object) -> float:
        return self.measure(test_case)

    def is_successful(self) -> bool:
        return bool(self.success)


class MemoryEffectsMetric(_EvidenceMetric):
    def __init__(self, violations: list[str]) -> None:
        self.violations = violations

    @property
    def __name__(self) -> str:
        return "Memory Effects"


class CompactionEvidenceMetric(_EvidenceMetric):
    """Check only the four original turns, before the independent conversation."""

    def __init__(self, driver: MemoryDriver, query: str) -> None:
        # DeepEval reconstructs metrics from attributes matching constructor parameters.
        self.driver = driver
        self.query = query
        problems = []
        if len(driver.agents) != 4 or len({id(agent) for agent in driver.agents}) != 1:
            problems.append("expected one agent across all four turns")
        if len(driver.summaries) != 2 or not all(
            summary.partition("\n")[2].strip() for summary in driver.summaries
        ):
            problems.append("expected two nonempty summaries")
        if len(driver.tails) != 2 or not all(
            len(tail) == 1 and isinstance(tail[0], HumanMessage) and tail[0].text == query
            for tail in driver.tails
        ):
            problems.append("each tail must contain only the report request")
        if (
            len(driver.prefixes) < len(driver.agents)
            or len(set(driver.prefixes)) != 1
            or "в тысячах рублей" not in driver.prefixes[0]
            or "в миллионах рублей" in driver.prefixes[0]
        ):
            problems.append("original thousands prefix missing or refreshed")
        self.violations = problems

    @property
    def __name__(self) -> str:
        return "Compaction Evidence"
