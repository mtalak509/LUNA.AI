"""Тесты сборки процесса/сессии: init_process, build_session_agent,
DEPRECATED-шим build_agent.

Реальный BaseAgent (граф + ChatOpenAI) в тестах не собираем — monkeypatch'им его фейком
и проверяем ФС-эффекты + собранный AgentConfig. init_process гоняем настоящий: клиенты
строятся конструкторами без сети, холдеры — module-level.
"""

from __future__ import annotations

import pytest

from core.agent import bootstrap
from core.agent.tools import _hitl, _subagents


class FakeBaseAgent:
    """Подмена BaseAgent: фиксирует, с чем его собрали."""

    def __init__(self, infra_config, agent_config):
        self.infra_config = infra_config
        self.agent_config = agent_config


@pytest.fixture
def holders_reset():
    """Сохранить/восстановить module-level холдеры — init_process их перезаписывает."""
    saved = (_subagents._factory, _hitl._registry)
    yield
    _subagents._factory, _hitl._registry = saved


@pytest.fixture
def fake_agent_cls(monkeypatch):
    monkeypatch.setattr(bootstrap, "BaseAgent", FakeBaseAgent)


# --- init_process (15.1) --------------------------------------------------------


def test_init_process_materializes_procedures_and_sets_holders(tmp_path, holders_reset):
    procedures_root = bootstrap.init_process(tmp_path)

    # процедурная память материализована в <root>/procedures, промпт main на месте
    assert procedures_root == tmp_path / "procedures"
    assert (procedures_root / bootstrap._MAIN_PROMPT_REL).is_file()

    assert _hitl.get_hitl_registry() is not None


def test_init_process_is_rerunnable(tmp_path, holders_reset):
    """Повторный вызов (рестарт дев-входа в тот же корень) не падает и обновляет копию."""
    first = bootstrap.init_process(tmp_path)
    second = bootstrap.init_process(tmp_path)
    assert first == second == tmp_path / "procedures"


# --- build_session_agent (15.1/15.5) ----------------------------------------------


def test_build_session_agent_layout_and_config(tmp_path, holders_reset, fake_agent_cls):
    procedures_root = bootstrap.init_process(tmp_path)
    session_root = tmp_path / "s1"

    agent = bootstrap.build_session_agent(session_root, procedures_root)

    assert (session_root / "workspace").is_dir()
    assert not (session_root / "workspace" / "notes" / "decisions.md").exists()
    cfg = agent.agent_config
    assert cfg.workspace_path == session_root / "workspace"
    assert cfg.namespace == "main"
    assert cfg.agent_scope == "main"
    assert cfg.is_subagent is False
    # промпт загружен из ОБЩЕГО procedures_root (не пустой, frontmatter срезан)
    assert cfg.agent_md
    assert not cfg.agent_md.lstrip().startswith("---")


def test_build_session_agent_two_sessions_isolated_layout(tmp_path, holders_reset, fake_agent_cls):
    """Две сессии от одного procedures_root — раздельные workspace."""
    procedures_root = bootstrap.init_process(tmp_path)
    a1 = bootstrap.build_session_agent(tmp_path / "s1", procedures_root)
    a2 = bootstrap.build_session_agent(tmp_path / "s2", procedures_root)
    assert a1.agent_config.workspace_path != a2.agent_config.workspace_path


# --- build_agent: DEPRECATED-шим ----------------------------------------------------


def test_build_agent_shim_warns_and_works(tmp_path, holders_reset, fake_agent_cls):
    """Шим жив (обратная совместимость), но кидает DeprecationWarning."""
    with pytest.warns(DeprecationWarning, match="init_process"):
        agent = bootstrap.build_agent(tmp_path)

    # эквивалентен паре: корень процесса = корень единственной сессии
    assert (tmp_path / "procedures" / bootstrap._MAIN_PROMPT_REL).is_file()
    assert agent.agent_config.workspace_path == tmp_path / "workspace"


def test_readonly_install_does_not_freeze_user_procedures(tmp_path, monkeypatch):
    source = tmp_path / "bundle"
    source.mkdir()
    prompt = source / "main_agent.ru.md"
    prompt.write_text("first")
    prompt.chmod(0o444)
    source.chmod(0o555)
    monkeypatch.setattr(bootstrap, "_REPO_PROCEDURES", source)
    try:
        dest = bootstrap._materialize_procedures(tmp_path / "user")
        assert dest.stat().st_mode & 0o200
        assert (dest / prompt.name).stat().st_mode & 0o200
        bootstrap._materialize_procedures(tmp_path / "user")
        assert (dest / prompt.name).read_text() == "first"
    finally:
        source.chmod(0o755)
        prompt.chmod(0o644)
