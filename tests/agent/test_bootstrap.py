"""Tests for process and session bootstrap.

Use real process initialization and a fake agent to exercise filesystem and
configuration behavior without making requests.
"""

from __future__ import annotations

import pytest

from core.agent import bootstrap
from core.agent.procedures import MAIN_PROMPT_REL
from core.agent.tools import _hitl, _subagents


class FakeBaseAgent:
    """Stand-in for BaseAgent: records how it was constructed."""

    def __init__(self, model, agent_config, history_policy):
        self.model = model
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
    assert (procedures_root / MAIN_PROMPT_REL).is_file()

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
    assert cfg.context.system_prompt
    assert not cfg.context.system_prompt.lstrip().startswith("---")


def test_build_session_agent_two_sessions_isolated_layout(tmp_path, holders_reset, fake_agent_cls):
    """Две сессии от одного procedures_root — раздельные workspace."""
    procedures_root = bootstrap.init_process(tmp_path)
    a1 = bootstrap.build_session_agent(tmp_path / "s1", procedures_root)
    a2 = bootstrap.build_session_agent(tmp_path / "s2", procedures_root)
    assert a1.agent_config.workspace_path != a2.agent_config.workspace_path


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


@pytest.mark.parametrize("mismatch", ["missing", "path", "protocol", "legacy"])
async def test_bound_turn(tmp_path, monkeypatch, mismatch):
    from langchain_core.messages import AIMessage
    from langchain_openai import ChatOpenAI

    from core import config
    from core.agent import base

    prefs = tmp_path / "config.toml"
    raw = """format = "luna.config.v2"
[providers.openai_compatible]
base_url = "https://test.invalid/a"
credential_url = "https://test.invalid/a"
credential_source = "environment"
[default_model]
provider = "openai_compatible"
model_id = "original"
api_type = "chat_completions"
base_url = "https://test.invalid/a"
"""
    prefs.write_text(raw)
    monkeypatch.delenv("OPENAI_COMPATIBLE_BASE_URL", raising=False)
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "first")
    binding = config.require_default(config.load_settings(tmp_path))
    root = tmp_path / "sessions/s"
    procedures = bootstrap.init_process(tmp_path)
    prompt = procedures / "agents/probe/agent.md"
    prompt.parent.mkdir(parents=True)
    prompt.write_text("# Probe")
    agent = bootstrap.build_session_agent(root, procedures)
    agent.model_binding = binding
    models = []

    async def summarize(model, messages):
        models.append(model)
        return AIMessage("summary")

    class Graph:
        async def astream(self, *args, **kwargs):
            factory = _subagents.get_subagent_factory()
            helper = factory.build(
                subagent_type="probe",
                uid="worker",
                workspace_path=root,
                session_root=root,
                zone=root / "worker",
            )
            assert helper.history_policy is factory.history_policy
            assert helper._store is None
            yield "custom", {}

    def graph(model, **kwargs):
        models.append(model)
        return Graph()

    async def compact(compactor, messages):
        await compactor._summarize(messages)
        return messages

    monkeypatch.setattr(base.HistoryCompactor, "maybe_compact", compact)
    monkeypatch.setattr(base, "create_agent", graph)
    monkeypatch.setattr(ChatOpenAI, "ainvoke", summarize)
    modes = dict(session_id="s", permission_mode="act", decision_mode="confirm")
    prefs.write_text(raw.replace("original", "changed"))
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "rotated")
    async for _ in agent.run_stream("first", **modes):
        pass
    main, summary, delegated = models
    assert main is delegated is summary
    assert main.model_name == "original"
    assert main.openai_api_key.get_secret_value() == "rotated"
    models.clear()
    history = root / ".runtime/messages.jsonl"
    before = history.read_bytes()
    if mismatch == "missing":
        prefs.write_text('format = "luna.config.v2"')
    elif mismatch == "path":
        monkeypatch.setenv("OPENAI_COMPATIBLE_BASE_URL", "https://test.invalid/b")
    elif mismatch == "protocol":
        prefs.write_text(raw.replace("[default_model]", 'api_type = "responses"\n[default_model]'))
    else:
        agent.model_binding = None
    monkeypatch.setattr(config, "scoped_key", lambda *_: pytest.fail("unexpected key lookup"))
    with pytest.raises(ValueError, match="new session"):
        async for _ in agent.run_stream("blocked", **modes):
            pass
    assert not models and history.read_bytes() == before


async def test_history_follows_saved_binding_when_default_changes(tmp_path, monkeypatch):
    from langchain_core.messages import AIMessage
    from pydantic import SecretStr

    from core.agent import base
    from core.config import InfraConfig, ProviderSettings

    def settings(name, api):
        root = f"https://{name}.invalid/v1"
        return ProviderSettings(
            provider=name,
            api_type=api,
            base_url=root,
            credential_url=root,
            api_key=SecretStr("test"),
        )

    original = settings("openai", "responses")
    changed = settings("openrouter", "chat_completions")
    cfg = InfraConfig(
        providers={"openai": original, "openrouter": changed},
        default_model=changed.bind("new"),
    )
    monkeypatch.setattr(bootstrap, "load_settings", lambda home, binding: cfg)
    seen = []

    class Graph:
        async def astream(self, payload, **kwargs):
            policy = _subagents.get_subagent_factory().history_policy
            seen.append(payload["messages"][0].content)
            assert policy.for_replay([answer])[0].content == seen[-1]
            yield "custom", {}

    monkeypatch.setattr(base, "create_agent", lambda **kwargs: Graph())
    procedures = bootstrap.init_process(tmp_path)
    block = {"type": "text", "text": "done", "id": "msg_1"}
    answer = AIMessage(content=[block], response_metadata={"object": "response"})
    for binding in (original.bind("old"), cfg.default_model):
        root = tmp_path / binding.model_id
        base.MessageStore(root).append([answer])
        agent = bootstrap.build_session_agent(root, procedures, model_binding=binding)
        async for _ in agent.run_stream(
            "next", permission_mode="act", decision_mode="confirm", session_id=binding.model_id
        ):
            pass
    assert seen == [[{"type": "text", "text": "done"}], [block]]


def test_managed_memory_tracks_creation_and_deletion_only_on_build(tmp_path, holders_reset):
    procedures = bootstrap.init_process(tmp_path)
    root = tmp_path / "sessions/s"
    empty = bootstrap.build_session_agent(root, procedures)
    memory = root / "workspace/LUNA.md"
    memory.write_text("new")
    loaded = bootstrap.build_session_agent(root, procedures)
    memory.unlink()
    assert empty.agent_config.context.memory == ()
    assert loaded.agent_config.context.memory[0].content == "new"
    assert bootstrap.build_session_agent(root, procedures).agent_config.context.memory == ()


async def test_interrupted_warning_stream_keeps_only_undelivered_notices(tmp_path, monkeypatch):
    from core.config import InfraConfig

    workspace = tmp_path / "project"
    workspace.mkdir()
    for source in ("LUNA.md", "other.md"):
        (workspace / source).mkdir()
    monkeypatch.setattr(bootstrap.ContextAssembler, "_sources", ("LUNA.md", "other.md"))
    agent = bootstrap.build_session_agent(
        tmp_path / "session", bootstrap.init_process(tmp_path), workspace_path=workspace
    )

    async def stream(*args, **kwargs):
        yield bootstrap.StreamEvent("main", "custom", {"type": "normal"})

    monkeypatch.setattr(bootstrap, "BaseAgent", FakeBaseAgent)
    monkeypatch.setattr(FakeBaseAgent, "run_stream", stream, raising=False)

    def turn():
        return agent._stream(InfraConfig(), None, None, "hello", "act", "confirm", "s")

    first = turn()
    event = await anext(first)
    assert event.data["type"] == "project_memory_warning"
    assert "LUNA.md" in event.data["message"]
    await first.aclose()
    second = [event async for event in turn()]
    assert [event.data["type"] for event in second] == ["project_memory_warning", "normal"]
    assert "other.md" in second[0].data["message"]
