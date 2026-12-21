import tomllib
from unittest.mock import AsyncMock

import pytest

from cli import commands, config, prompt


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CLI_ROOT", tmp_path)
    monkeypatch.setitem(config.state, "display", "compact")
    return tmp_path / "setting.toml"


async def test_display_persists(settings, monkeypatch):
    assert config.load_display() == "compact"
    await commands.handle_command("/display full")
    assert config.state["display"] == "full"
    assert tomllib.loads(settings.read_text()) == {"display_mode": "full"}
    assert config.load_display() == "full"
    await commands.handle_command("/display off")
    assert config.load_display() == "full"
    menu = AsyncMock(side_effect=[None, "compact"])
    monkeypatch.setattr(prompt, "is_interactive", lambda: True)
    monkeypatch.setattr("cli.setup.navigation.choose", menu)
    await commands.handle_command("/display")
    assert menu.await_args.args[2] == "full"
    assert config.state["display"] == "full"
    await commands.handle_command("/display")
    assert config.load_display() == "compact"


@pytest.mark.parametrize(
    "bad", [b"\xff", b"broken", b"display_mode = 123", b"display_mode = 'off'"]
)
def test_invalid_settings(settings, bad):
    settings.write_bytes(bad)
    assert config.load_display() == "compact"


async def test_failed_save(settings, capsys):
    settings.mkdir()
    await commands.handle_command("/display full")
    assert config.state["display"] == "full"
    assert "could not save" in capsys.readouterr().out.lower()
    assert list(settings.parent.iterdir()) == [settings]
