"""Shared DeepEval metrics and the LLM judge they run on.

The judge is a separate model: an agent must not grade itself.
Claude oversees the judge — it spot-checks verdicts against the run artifacts.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from deepeval.metrics import ArgumentCorrectnessMetric, BaseMetric, GEval, ToolCorrectnessMetric
from deepeval.models import OpenAIModel, OpenRouterModel
from deepeval.models.utils import EvaluationCost
from deepeval.test_case import LLMTestCase, SingleTurnParams
from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI

from core.providers.registry import connect
from tests.evals.config import EvalSettings, eval_settings


class OpenRouterJudge(OpenRouterModel):
    """DeepEval evaluation model backed by a chat model on OpenRouter.

    Subclasses `OpenRouterModel` so DeepEval treats the judge as a native model and adds each
    call's billed cost into the run total (`token cost: … USD`). The amount is the dollars
    OpenRouter reports on the response, not a local price table.

    `generate` takes no `schema` argument on purpose: DeepEval then falls back to asking for JSON
    in the prompt and parsing the text, which works with any model — free ones often lack
    structured-output support. `generate_raw_response` is refused for the same reason: GEval would
    otherwise score from log probabilities on the inherited gateway client.
    """

    def __init__(self, settings: EvalSettings) -> None:
        model_name = settings.judge_model
        model = connect(settings.connection()).build_model(model_name)
        if not isinstance(model, ChatOpenAI):
            raise TypeError("Expected a ChatOpenAI judge")
        self._name = model_name
        model.temperature = 0
        model.extra_body = {"usage": {"include": True}}
        self._chat = model

    def load_model(self) -> ChatOpenAI:
        return self._chat

    def generate(self, prompt: str) -> tuple[str, EvaluationCost]:
        return _reply(self._chat.invoke(prompt))

    async def a_generate(self, prompt: str) -> tuple[str, EvaluationCost]:
        return _reply(await self._chat.ainvoke(prompt))

    def generate_raw_response(self, *args: object, **kwargs: object) -> tuple[object, float]:
        raise AttributeError("log probabilities are not used; the judge answers in JSON")

    async def a_generate_raw_response(
        self, *args: object, **kwargs: object
    ) -> tuple[object, float]:
        raise AttributeError("log probabilities are not used; the judge answers in JSON")

    def get_model_name(self) -> str:
        return self._name


def _reply(message: AIMessage) -> tuple[str, EvaluationCost]:
    """Text plus the dollars OpenRouter billed for this call."""
    usage = (message.response_metadata or {}).get("token_usage") or {}
    raw = usage.get("cost")
    if raw is None:
        raise RuntimeError(
            "OpenRouter did not report a billed cost for this judge call "
            "(expected usage.cost). The request sends usage.include."
        )
    tokens = message.usage_metadata or {}
    return message.text, EvaluationCost(
        float(raw), tokens.get("input_tokens"), tokens.get("output_tokens")
    )


@cache
def judge() -> OpenAIModel | OpenRouterJudge:
    """Build the judge lazily so offline collection needs no credentials."""
    settings = eval_settings()
    if settings.provider == "openai":
        # DeepEval's catalog may lag new models. Standard short-context USD per token:
        # https://developers.openai.com/api/docs/pricing
        sol = settings.judge_model == "gpt-6.2-sol"
        return OpenAIModel(
            model=settings.judge_model,
            api_key=settings.api_key.get_secret_value(),
            base_url=settings.connection().base_url,
            temperature=1 if settings.judge_model.startswith("gpt-6") else None,
            cost_per_input_token=2e-6 if sol else None,
            cost_per_output_token=10e-6 if sol else None,
        )
    return OpenRouterJudge(settings)


def tool_trajectory(*, exact: bool = False) -> ToolCorrectnessMetric:
    """Require the expected tools in order. Exact matching also rejects extra calls."""
    return ToolCorrectnessMetric(
        model=judge(), threshold=1.0, should_consider_ordering=True, should_exact_match=exact
    )


def argument_correctness() -> ArgumentCorrectnessMetric:
    """Judge: are the tool arguments the right ones for what the user asked."""
    return ArgumentCorrectnessMetric(model=judge(), threshold=0.7)


def scenario_correctness(criteria: list[str]) -> GEval:
    """Judge: the scenario's own plain-language criteria, checked step by step."""
    return GEval(
        name="Correctness",
        evaluation_steps=criteria,
        evaluation_params=[
            SingleTurnParams.INPUT,
            SingleTurnParams.ACTUAL_OUTPUT,
            SingleTurnParams.TOOLS_CALLED,
        ],
        model=judge(),
        threshold=0.7,
    )


class WorkspaceStateMetric(BaseMetric):
    """Deterministic: the workspace after the run equals the expected one, file for file.

    Compares the project files on disk. Session resources live outside the working tree.
    """

    def __init__(self, actual: Path, expected: Path, *, absent: tuple[str, ...] = ()) -> None:
        self.threshold = 1.0
        self.actual = actual
        self.expected = expected
        self.absent = absent

    @property
    def __name__(self) -> str:  # type: ignore[override]
        return "Workspace State"

    def measure(self, test_case: LLMTestCase, *args: object, **kwargs: object) -> float:
        actual, expected = _files(self.actual), _files(self.expected)
        problems = [f"unexpected file: {p}" for p in sorted(actual.keys() - expected.keys())]
        problems += [f"missing file: {p}" for p in sorted(expected.keys() - actual.keys())]
        problems += [
            f"content differs: {p}"
            for p in sorted(actual.keys() & expected.keys())
            if actual[p] != expected[p]
        ]
        for path in self.absent:
            target = self.actual / path
            if target.exists() or target.is_symlink():
                problems.append(f"path still present: {path}")
        self.score = 0.0 if problems else 1.0
        self.reason = "; ".join(problems) or "workspace matches the expected state"
        self.success = not problems
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args: object, **kwargs: object) -> float:
        return self.measure(test_case)

    def is_successful(self) -> bool:
        return bool(self.success)


def _files(root: Path) -> dict[str, str]:
    """Text files by relative path; line endings normalised (tools write CRLF on Windows)."""
    return {
        p.relative_to(root).as_posix(): p.read_text(encoding="utf-8").replace("\r\n", "\n")
        for p in root.rglob("*")
        if p.is_file()
    }
