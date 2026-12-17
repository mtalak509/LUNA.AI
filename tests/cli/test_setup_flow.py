"""Offline CLI setup through real draft, menu and persistence boundaries."""

import io

import pytest

from cli import app, commands, prompt, session
from cli.setup import connection, models, probe
from core import config
from core.config import SetupDraft, load_settings, save_settings


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "clean"
    monkeypatch.setattr(config, "LUNA_HOME", path)
    monkeypatch.setattr(session, "LUNA_HOME", path)
    monkeypatch.setattr(app, "CLI_ROOT", path / "cli")
    monkeypatch.setattr(prompt, "is_interactive", lambda: True)
    for name in ("OPENAI", "ANTHROPIC", "OLLAMA"):
        for suffix in ("API_KEY", "BASE_URL"):
            monkeypatch.delenv(f"{name}_{suffix}", raising=False)
    return path


def menus(monkeypatch, *actions):
    from cli.setup import flow

    pending = list(actions)

    async def choose(title, items, selected_id=None):
        action = pending.pop(0)
        if isinstance(action, type):
            raise action
        if isinstance(action, tuple):
            action, expected = action
            assert selected_id == expected
        assert action in dict(items), (action, items)
        return action

    for module in (connection, models, probe, flow):
        monkeypatch.setattr(module, "choose", choose)
    return pending


async def test_setup_lifecycle(home, monkeypatch, capsys):
    from cli.setup import flow

    menus(monkeypatch, "exit")
    await app.main()
    assert "Welcome to LUNA" in capsys.readouterr().out
    assert not (home / "config.toml").exists()

    async def key(*args, **kwargs):
        return "sample"

    selected = []

    async def model(provider, *, selected_id=None):
        selected.append(selected_id)
        return "a" if provider.settings.provider == "openai" else "b"

    monkeypatch.setattr(connection, "read_field", key)
    monkeypatch.setattr(flow, "pick_model", model)
    pending = menus(
        monkeypatch,
        "start",
        "openai",
        "key",
        "enter",
        "continue",
        "skip",
        "back",
        "back",
        "skip",
        "save",
        "providers",
        "anthropic",
        "key",
        "enter",
        "continue",
        "save",
        "back",
        "default",
        "anthropic",
        "save",
        "exit",
    )

    async def repl():
        current = session.projects()
        assert current.selected and prompt.model_label() == "openai · a"
        await commands.handle_command("/setup")
        assert prompt.model_label() == "openai · a"
        await commands.handle_command("/reset")
        assert prompt.model_label() == "anthropic · b"

    monkeypatch.setattr(app, "_run_repl", repl)
    await app.main()
    assert not pending and selected == [None, "a", None]

    async def restart():
        assert prompt.model_label() == "anthropic · b"

    monkeypatch.setattr(app, "_run_repl", restart)
    await app.main()
    assert selected == [None, "a", None]


@pytest.mark.parametrize("cancel", [KeyboardInterrupt, EOFError])
async def test_cancel(home, monkeypatch, cancel):
    menus(monkeypatch, "start", "ollama", "key", "anonymous", "continue")
    from cli.setup import flow

    async def interrupted(*args, **kwargs):
        raise cancel

    monkeypatch.setattr(flow, "pick_model", interrupted)
    await app.main()
    assert not (home / "config.toml").exists()


@pytest.mark.parametrize("line", ["/help", "/setup", "question"])
async def test_pipe(home, monkeypatch, line, capsys):
    monkeypatch.setattr(prompt, "is_interactive", lambda: False)
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{line}\n/quit\n"))
    if line == "/help":
        await app.main()
        assert "/setup" in capsys.readouterr().out
    else:
        with pytest.raises(SystemExit, match="luna setup"):
            await app.main()
    assert not (home / "config.toml").exists()


def test_standalone_pipe(home, monkeypatch):
    monkeypatch.setattr(prompt, "is_interactive", lambda: False)
    monkeypatch.setattr("sys.argv", ["luna", "setup"])
    with pytest.raises(SystemExit, match="terminal"):
        app.run()
    assert not (home / "procedures").exists()


async def test_corrupt(home):
    home.mkdir()
    path = home / "config.toml"
    path.write_text("[invalid")
    with pytest.raises(SystemExit, match="config.toml"):
        await app.main()
    assert path.read_text() == "[invalid"


async def test_reselect_changed_default_and_cancel(home, monkeypatch):
    from cli.setup import flow

    draft = SetupDraft(load_settings(home))
    draft.edit("ollama")
    draft.use_anonymous()
    draft.select_default("old")
    save_settings(home, draft)

    async def url(*args, **kwargs):
        return "http://localhost:1234"

    monkeypatch.setattr(connection, "read_field", url)
    ids = iter([None, "new"])

    async def model(provider, *, selected_id=None):
        assert selected_id is None
        return next(ids)

    monkeypatch.setattr(flow, "pick_model", model)
    for actions, expected in [(("back", "back"), "old"), (("save",), "new")]:
        pending = menus(
            monkeypatch,
            "providers",
            "ollama",
            "url",
            "key",
            "anonymous",
            "continue",
            "save",
            *actions,
            "back",
            "exit",
        )
        await app.main(setup=True)
        assert not pending
        assert load_settings(home).default_model.model_id == expected
    assert not (home / "procedures").exists()


async def test_repair_missing_key_and_confirm_removal(home, monkeypatch):
    draft = SetupDraft(load_settings(home))
    draft.edit("ollama")
    draft.use_anonymous()
    draft.edit("openai")
    draft.set_key("lost")
    draft.select_default("a")
    save_settings(home, draft)
    (home / ".env").unlink()

    async def key(*args, **kwargs):
        return "replacement"

    async def repl():
        assert prompt.model_label() == "openai · a"

    monkeypatch.setattr(connection, "read_field", key)
    monkeypatch.setattr(app, "_run_repl", repl)
    pending = menus(
        monkeypatch,
        "providers",
        "openai",
        "key",
        "enter",
        "continue",
        "save",
        ("ollama", "openai"),
        "continue",
        "remove",
        "cancel",
        ("remove", "remove"),
        "remove",
        "back",
        "exit",
    )
    await app.main()
    cfg = load_settings(home)
    assert not pending and list(cfg.providers) == ["openai"]
    assert cfg.providers["openai"].api_key.get_secret_value() == "replacement"


async def test_invalid_settings_are_not_echoed(home, monkeypatch):
    def invalid():
        raise ValueError("untrusted configuration detail")

    monkeypatch.setattr(app, "get_config", invalid)
    with pytest.raises(SystemExit, match="config.toml") as error:
        await app.main()
    assert "untrusted" not in str(error.value)


async def test_pipe_no_input_prompt(home, monkeypatch):
    monkeypatch.setattr(prompt, "is_interactive", lambda: False)
    calls = []

    def read(*args):
        calls.extend(args)
        return "/quit"

    monkeypatch.setattr("builtins.input", read)
    await app.main()
    assert not calls


async def test_back_to_connection_preserves_edits_and_cursor(home, monkeypatch):
    from cli.setup import flow

    async def model(provider, *, selected_id=None):
        assert provider.settings.credential_source == "anonymous"
        assert (app.CLI_ROOT).exists()
        return None

    monkeypatch.setattr(flow, "pick_model", model)
    pending = menus(
        monkeypatch,
        "start",
        "ollama",
        "key",
        "anonymous",
        "continue",
        ("continue", "continue"),
        ("back", "continue"),
        ("back", "ollama"),
        "exit",
    )
    await app.main()
    assert not pending and not (home / "config.toml").exists()
