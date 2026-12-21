"""Offline checks for isolated agent and judge connections."""

import pytest
from deepeval.models import OpenAIModel
from pydantic import ValidationError

from core.agent import bootstrap
from core.config import require_default
from tests.evals.config import EvalSettings, eval_settings
from tests.evals.metrics import judge


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path):
    for name in ("PROVIDER", "API_KEY", "AGENT_MODEL", "JUDGE_MODEL"):
        monkeypatch.delenv(f"EVAL_{name}", raising=False)
    monkeypatch.setitem(EvalSettings.model_config, "env_file", tmp_path / "evals.env")
    eval_settings.cache_clear()
    judge.cache_clear()
    yield
    eval_settings.cache_clear()
    judge.cache_clear()


def test_openai_agent_and_judge_share_only_eval_credentials(monkeypatch, tmp_path):
    (tmp_path / "evals.env").write_text(
        "EVAL_PROVIDER=openai\nEVAL_API_KEY=file-key\n"
        "EVAL_AGENT_MODEL=gpt-4.1-mini\nEVAL_JUDGE_MODEL=gpt-4.1\n"
    )
    monkeypatch.setenv("OPENAI_API_KEY", "cli-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("EVAL_API_KEY", "eval-key")
    cfg = eval_settings().agent_config()
    binding = require_default(cfg)
    session = bootstrap.build_session_agent(
        tmp_path / "session",
        bootstrap._REPO_PROCEDURES,
        settings=cfg,
        model_binding=binding,
    )
    monkeypatch.setattr(bootstrap, "load_settings", lambda *a, **kw: pytest.fail("CLI settings"))
    monkeypatch.setattr(session, "_stream", lambda settings, model, *args: model)
    agent = session.run_stream(
        "hello", permission_mode="act", decision_mode="accept_all", session_id="eval"
    )
    assert agent.model_name == "gpt-4.1-mini"
    assert agent.use_responses_api
    assert agent.openai_api_key.get_secret_value() == "eval-key"
    assert agent.openai_api_base == "https://api.openai.com/v1"
    grader = judge()
    assert isinstance(grader, OpenAIModel)
    assert grader.api_key.get_secret_value() == "eval-key"
    assert grader.base_url == agent.openai_api_base
    assert grader.get_model_name() == "gpt-4.1"
    assert float(grader.calculate_cost(100, 10)) > 0


@pytest.mark.parametrize("key", [None, "   "])
def test_no_fallback_to_cli_keys(monkeypatch, key):
    monkeypatch.setenv("OPENAI_API_KEY", "cli")
    monkeypatch.setenv("OPENROUTER_API_KEY", "cli")
    monkeypatch.setenv("EVAL_PROVIDER", "openai")
    monkeypatch.setenv("EVAL_AGENT_MODEL", "agent")
    monkeypatch.setenv("EVAL_JUDGE_MODEL", "judge")
    if key is not None:
        monkeypatch.setenv("EVAL_API_KEY", key)
    with pytest.raises(RuntimeError, match="evals.env") as error:
        judge()
    assert "api_key" in str(error.value)


def test_reject_self_grading_without_disclosing_key():
    with pytest.raises(ValidationError, match="must differ") as error:
        EvalSettings(provider="openai", agent_model="same", judge_model="same ", api_key="private")
    assert "private" not in str(error.value)


def test_sol_judge_uses_supported_temperature_and_estimates_cost(monkeypatch):
    monkeypatch.setenv("EVAL_PROVIDER", "openai")
    monkeypatch.setenv("EVAL_AGENT_MODEL", "gpt-6-luna")
    monkeypatch.setenv("EVAL_JUDGE_MODEL", "gpt-6.2-sol")
    monkeypatch.setenv("EVAL_API_KEY", "test")
    grader = judge()
    assert grader.temperature == 1
    assert grader.calculate_cost(1000, 100) == pytest.approx(0.003)


def test_reject_legacy_router_judge_before_openai_request(monkeypatch, tmp_path):
    (tmp_path / "evals.env").write_text(
        "EVAL_PROVIDER=openai\nEVAL_API_KEY=test\n"
        "EVAL_AGENT_MODEL=gpt-6-luna\nEVAL_JUDGE_MODEL=gpt-6.2-sol\n"
    )
    monkeypatch.setenv("EVAL_JUDGE_MODEL", "openai/gpt-6.1-terra")
    with pytest.raises(RuntimeError, match="root .env"):
        judge()
