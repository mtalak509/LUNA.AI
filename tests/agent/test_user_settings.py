import os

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
    assert not config.get_config().providers
    assert not (user_home / ".env").exists()
    prefs = user_home / "config.toml"
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    prefs.write_text('[openrouter]\nllm_model = "old"\n')
    assert config.get_config().default_model is None
    monkeypatch.delenv("OPENAI_COMPATIBLE_BASE_URL", raising=False)
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "process")
    prefs.write_text(V2)
    cfg = config.get_config()
    assert cfg.providers["openai_compatible"].api_key.get_secret_value() == "process"
    assert config.require_default(cfg).model_id == "namespace/Model"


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
    monkeypatch.delenv("OPENAI_COMPATIBLE_BASE_URL", raising=False)
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "process")
    prefs.write_text(V2.replace('enabled_tools = ["knowledge_base_search"]', ""))
    observed = []
    pools = []

    class Graph:
        async def astream(self, *args, **kwargs):
            factory = get_subagent_factory()
            observed.append(factory.model.model_name)
            yield "custom", {}
            assert get_subagent_factory() is factory

    def make_graph(**kwargs):
        pools.append([tool.name for tool in kwargs["tools"]])
        return Graph()

    monkeypatch.setattr(base, "create_agent", make_graph)
    agent = bootstrap.build_session_agent(
        tmp_path / "session",
        bootstrap.init_process(tmp_path),
        config_home=user_home,
        model_binding=config.require_default(config.get_config()),
    )
    modes = dict(session_id="abc", permission_mode="act", decision_mode="confirm")
    turn = agent.run_stream("first", **modes)
    await anext(turn)
    prefs.write_text(
        V2.replace("knowledge_base_search", "read").replace("namespace/Model", "other")
    )
    async for _ in turn:
        pass
    async for _ in agent.run_stream("second", **modes):
        pass

    assert "write" in pools[0]
    assert pools[1] == ["read"]
    assert observed == ["namespace/Model", "namespace/Model"]
    prefs.write_text('format = "sensitive-invalid-value"')
    with pytest.raises(ValueError, match="format") as error:
        await anext(agent.run_stream("bad", **modes))
    assert "sensitive-invalid-value" not in str(error.value)


@pytest.mark.skipif(os.name != "nt", reason="Windows credential ACL")
def test_windows_credential_file_only_grants_access_to_current_user(user_home):
    import win32api
    import win32con
    import win32security

    config.read_credentials(user_home)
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
    monkeypatch.delenv("OPENAI_COMPATIBLE_BASE_URL", raising=False)
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "first")
    prefs.write_text(V2)
    models, modes = [], []

    class Graph:
        async def astream(self, *args, **kwargs):
            context = kwargs["context"]
            modes.append((context.permission_mode, context.decision_mode))
            yield "custom", {}

    def build_graph(model, **kwargs):
        models.append((model.model_name, model.openai_api_key.get_secret_value()))
        return Graph()

    monkeypatch.setattr(base, "create_agent", build_graph)
    procedures = bootstrap.init_process(tmp_path)
    manager = SessionManager(user_home / "sessions", bootstrap.build_agent_factory(procedures))
    binding = config.require_default(config.get_config())
    _, session = manager.create_session("standalone", model_binding=binding)
    try:
        session.run_turn("cancel")
        assert session.cancel_turn()
        await session.wait_turn()
        assert not models
        session.run_turn("first")
        prefs.write_text(V2.replace("namespace/Model", "later"))
        monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "second")
        session.set_modes(permission_mode="plan", decision_mode="accept_all")
        await session.wait_turn()
        session.run_turn("second")
        await session.wait_turn()
        assert models == [("namespace/Model", "first"), ("namespace/Model", "second")]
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
    assert cfg.default_model is None and not cfg.providers
    assert prefs.read_bytes() == original
    assert not any(tool.name.startswith("knowledge_base_") for tool in bootstrap.FULL_POOL)


def test_unknown_settings_still_rejected(user_home):
    (user_home / "config.toml").write_text('rag_enabled = true\n[ollama]\nllm_modle = "typo"\n')
    with pytest.raises(ValueError, match="ollama"):
        config.get_config()


V2 = """format = "luna.config.v2"
enabled_tools = ["knowledge_base_search"]
[http]
timeout_s = 17
[default_model]
provider = "openai_compatible"
base_url = "https://host/demo/v1/"
api_type = "responses"
model_id = "namespace/Model"
[providers.openai_compatible]
base_url = "https://host/demo/v1///"
api_type = "responses"
credential_source = "environment"
credential_url = "https://host/demo/v1"
"""


def test_binding(user_home, monkeypatch):
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "dummy-secret")
    monkeypatch.delenv("OPENAI_COMPATIBLE_BASE_URL", raising=False)
    monkeypatch.delenv("HTTP_TIMEOUT_S", raising=False)
    (user_home / "config.toml").write_text(V2)
    cfg = config.load_settings(user_home)
    binding = config.require_default(cfg)
    connection = cfg.providers["openai_compatible"]
    assert cfg.default_model == binding == connection.bind("namespace/Model")
    assert cfg.enabled_tools == [] and cfg.http.timeout_s == 17
    assert binding.base_url == "https://host/demo/v1"
    with pytest.raises(ValueError):
        binding.model_id = "other"
    assert connection.api_key.get_secret_value() == "dummy-secret"
    assert "dummy-secret" not in repr(cfg)
    assert "api_key" not in cfg.model_dump_json()


def test_binding_override_does_not_redirect_default(user_home, monkeypatch):
    (user_home / "config.toml").write_text(V2)
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "dummy-secret")
    monkeypatch.setenv("OPENAI_COMPATIBLE_BASE_URL", "http://host:7777/Case/")
    cfg = config.load_settings(user_home)
    assert cfg.stored_providers["openai_compatible"].base_url == "https://host/demo/v1"
    assert cfg.providers["openai_compatible"].base_url == "http://host:7777/Case"
    assert cfg.providers["openai_compatible"].api_key is None
    with pytest.raises(ValueError, match="setup"):
        config.require_default(cfg)


def test_binding_missing(user_home):
    cfg = config.load_settings(user_home)
    assert cfg.default_model is None and not cfg.providers
    with pytest.raises(ValueError, match="setup"):
        config.require_default(cfg)


def test_binding_legacy(user_home):
    path = user_home / "config.toml"
    raw = 'enabled_tools = []\n[openrouter]\nllm_model = "old"\n'
    path.write_text(raw)
    legacy = config.load_settings(user_home)
    assert legacy.default_model is None and not legacy.providers
    assert legacy.enabled_tools == [] and path.read_text() == raw


@pytest.mark.parametrize(
    "raw",
    [
        "[bad",
        'format = "future"',
        'format = "luna.config.v2"\n[providers.fake]',
        V2 + 'api_key = "dummy-secret"',
        '[openrouter]\napi_key = "dummy-secret"',
        '[qdrant]\napi_key = "dummy-secret"',
        V2.replace("responses", "messages"),
        V2.replace("namespace/Model", " "),
        V2.replace("https://host", "https://dummy-secret@host"),
        V2.replace("https://host", "https://host:65536"),
        V2.replace("https://host", "https://"),
        V2.replace("https://host", "https://host?dummy-secret"),
        V2.replace("https://host", "https://host#"),
        V2.replace("https://host", "ftp://host"),
        V2.replace("https://host", "https://bad host"),
    ],
)
def test_binding_malformed(user_home, raw):
    (user_home / "config.toml").write_text(raw)
    with pytest.raises(ValueError) as error:
        config.load_settings(user_home)
    assert "dummy-secret" not in str(error.value)


@pytest.mark.parametrize(
    "provider, api_type",
    [
        ("openai", "responses"),
        ("anthropic", "messages"),
        ("ollama", "chat_completions"),
        ("openrouter", "chat_completions"),
    ],
)
def test_binding_provider_defaults(provider, api_type):
    assert config.provider_defaults(provider).api_type == api_type


@pytest.mark.parametrize("source", ["file", "environment"])
def test_binding_missing_selected_key(user_home, monkeypatch, source):
    monkeypatch.delenv("OPENAI_COMPATIBLE_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_COMPATIBLE_API_KEY", raising=False)
    path = user_home / "config.toml"
    path.write_text(V2.replace("environment", source))
    with pytest.raises(ValueError, match="setup"):
        config.require_default(config.load_settings(user_home))
    path.write_text(V2.replace("environment", "anonymous"))
    assert config.require_default(config.load_settings(user_home)).model_id == "namespace/Model"


def test_binding_ipv6_authority():
    assert config.normalize_url("https://[::1]:443/v1/") == "https://[::1]:443/v1"
    with pytest.raises(ValueError):
        config.normalize_url("https://[::1]suffix/v1")
    with pytest.raises(ValueError):
        config.normalize_url("https://bad|host/v1")
