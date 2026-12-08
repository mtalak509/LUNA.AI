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
            observed.append((factory.config.openrouter.llm_model, factory.config.rag_enabled))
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
    prefs.write_text(
        'enabled_tools = ["read"]\nrag_enabled = true\n[openrouter]\nllm_model = "b"\n'
    )
    async for _ in turn:
        pass
    async for _ in agent.run_stream("second", **modes):
        pass
    assert models == ["a", "b"]
    assert "write" in pools[0]
    assert pools[1] == ["read"]
    assert observed == [("a", False), ("b", True)]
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
