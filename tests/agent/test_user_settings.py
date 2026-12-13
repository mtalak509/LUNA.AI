import os
import stat

import pytest

from core import config
from core.agent import base, bootstrap
from core.agent.tools._subagents import get_subagent_factory


@pytest.fixture
def user_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(config, "LUNA_HOME", home)
    for name in ("LLM_PROVIDER", "OPENROUTER_API_KEY", "OPENROUTER_LLM_MODEL", "RAG_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    return home


def test_settings_sources(user_home, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("OPENROUTER_API_KEY=project\n")
    assert not config.get_config().openrouter.api_key
    creds = user_home / ".env"
    if os.name == "posix":
        assert stat.S_IMODE(creds.stat().st_mode) == 0o600
    creds.write_text("OPENROUTER_API_KEY=home\n")
    (user_home / "config.toml").write_text('[openrouter]\nllm_model = "first"\n')
    assert config.get_config().openrouter.api_key == "home"
    assert config.get_config().openrouter.llm_model == "first"
    monkeypatch.setenv("OPENROUTER_API_KEY", "process")
    monkeypatch.setenv("OPENROUTER_LLM_MODEL", "overridden")
    assert config.get_config().openrouter.api_key == "process"
    assert config.get_config().openrouter.llm_model == "overridden"


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode bits")
def test_reject_broad_credentials(user_home):
    creds = user_home / ".env"
    creds.write_text("OPENROUTER_API_KEY=secret\n")
    creds.chmod(0o644)
    with pytest.raises(ValueError, match="0600") as error:
        config.get_config()
    assert "secret" not in str(error.value)


async def test_open_session_refreshes_on_turn_only(user_home, tmp_path, monkeypatch):
    prefs = user_home / "config.toml"
    prefs.write_text('[openrouter]\nllm_model = "a"\n')
    observed = []
    pools = []

    class Graph:
        async def astream(self, *args, **kwargs):
            factory = get_subagent_factory()
            observed.append((factory.config.openrouter.llm_model, factory.config.enabled_tools))
            yield "custom", {}
            assert get_subagent_factory() is factory

    def make_graph(**kwargs):
        pools.append([tool.name for tool in kwargs["tools"]])
        return Graph()

    monkeypatch.setattr(base, "create_agent", make_graph)
    models = []
    monkeypatch.setattr(
        base, "build_chat_model", lambda cfg: models.append(cfg.openrouter.llm_model)
    )
    agent = bootstrap.build_session_agent(tmp_path / "session", bootstrap.init_process(tmp_path))
    modes = dict(session_id="abc", permission_mode="act", decision_mode="confirm")
    turn = agent.run_stream("first", **modes)
    await anext(turn)
    prefs.write_text('enabled_tools = ["read"]\n[openrouter]\nllm_model = "b"\n')
    async for _ in turn:
        pass
    async for _ in agent.run_stream("second", **modes):
        pass
    assert models == ["a", "b"]
    assert "write" in pools[0]
    assert pools[1] == ["read"]
    assert observed == [("a", None), ("b", ["read"])]
    prefs.write_text('llm_provider = "sensitive-invalid-value"')
    with pytest.raises(ValueError, match="llm_provider") as error:
        await anext(agent.run_stream("bad", **modes))
    assert "sensitive-invalid-value" not in str(error.value)


@pytest.mark.skipif(os.name != "nt", reason="Windows credential ACL")
def test_windows_credential_file_only_grants_access_to_current_user(user_home):
    import win32api
    import win32con
    import win32security

    config.get_config()
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    user, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
    descriptor = win32security.GetFileSecurity(
        str(user_home / ".env"),
        win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
    )
    assert descriptor.GetSecurityDescriptorOwner() == user
    acl = descriptor.GetSecurityDescriptorDacl()
    assert acl.GetAceCount() == 1
    assert acl.GetAce(0)[2] == user


async def test_admission_freezes_settings_and_modes_before_scheduling(
    user_home, tmp_path, monkeypatch
):
    from core.agent.session import SessionManager

    prefs = user_home / "config.toml"
    prefs.write_text('[openrouter]\nllm_model = "accepted"\n')
    models, modes = [], []

    class Graph:
        async def astream(self, *args, **kwargs):
            context = kwargs["context"]
            modes.append((context.permission_mode, context.decision_mode))
            yield "custom", {}

    monkeypatch.setattr(base, "create_agent", lambda **kwargs: Graph())
    monkeypatch.setattr(
        base, "build_chat_model", lambda cfg: models.append(cfg.openrouter.llm_model)
    )
    procedures = bootstrap.init_process(tmp_path)
    manager = SessionManager(tmp_path / "sessions", bootstrap.build_agent_factory(procedures))
    _, session = manager.create_session("standalone")
    try:
        session.run_turn("first")
        prefs.write_text('[openrouter]\nllm_model = "later"\n')
        session.set_modes(permission_mode="plan", decision_mode="accept_all")
        await session.wait_turn()
        session.run_turn("second")
        await session.wait_turn()
        assert models == ["accepted", "later"]
        assert modes == [("act", "confirm"), ("plan", "accept_all")]
    finally:
        await manager.close()


@pytest.mark.parametrize(
    ("tools", "remaining"),
    [(["read", "knowledge_base_search"], ["read"]), (["knowledge_base_get_reference"], [])],
)
def test_retired_settings_preserve_tool_restrictions(user_home, monkeypatch, tools, remaining):
    monkeypatch.setenv("RAG_ENABLED", "true")
    monkeypatch.delenv("OLLAMA_LLM_MODEL", raising=False)
    prefs = user_home / "config.toml"
    prefs.write_text(
        f"enabled_tools = {tools!r}\n"
        'rag_enabled = true\n[qdrant]\nhost = "example.invalid"\n'
        '[embedding]\nmodel = "old"\n[ollama]\nllm_model = "local"\n'
        'embedding_model = "old"\nembed_keep_alive = "-1m"\n'
    )
    original = prefs.read_bytes()
    cfg = config.get_config()
    assert cfg.enabled_tools == remaining
    assert cfg.ollama.llm_model == "local"
    assert prefs.read_bytes() == original
    assert not any(tool.name.startswith("knowledge_base_") for tool in bootstrap.FULL_POOL)


def test_unknown_settings_still_rejected(user_home):
    (user_home / "config.toml").write_text('rag_enabled = true\n[ollama]\nllm_modle = "typo"\n')
    with pytest.raises(ValueError, match="ollama"):
        config.get_config()
