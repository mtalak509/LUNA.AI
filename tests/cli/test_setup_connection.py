from unittest.mock import AsyncMock

import pytest
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from cli.setup import connection, models, probe
from core.config import InfraConfig, SetupDraft
from core.providers.probe import ProbeResult
from core.providers.registry import connect


async def test_change_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "old")
    monkeypatch.delenv("OPENAI_COMPATIBLE_BASE_URL", raising=False)
    draft = SetupDraft(InfraConfig())
    draft.edit("openai_compatible", "https://old.test/v1")
    draft.use_environment()
    draft.select_default("old")
    menu = AsyncMock(side_effect=["url", "continue", "key", "anonymous", "continue"])
    monkeypatch.setattr(connection, "choose", menu)
    monkeypatch.setattr(connection, "read_field", AsyncMock(return_value="https://new.test/api/v1"))
    assert await connection.edit_connection(draft, "openai_compatible")
    assert "detached" in str(menu.await_args_list[2]).lower()
    assert "https://new.test/api/v1" in str(menu.await_args_list[3])
    provider = connect(draft.connection())
    request_keys = []

    async def capture(*, refresh: bool) -> list:
        request_keys.append(provider.settings.api_key)
        return []

    monkeypatch.setattr(provider, "list_models", capture)
    monkeypatch.setattr(models, "choose", AsyncMock(return_value="back"))
    assert await models.pick_model(provider) is None
    assert request_keys == [None] and draft.requires_reselection


async def test_protocol_and_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_COMPATIBLE_BASE_URL", "https://server.test/v1")
    draft = SetupDraft(InfraConfig())
    draft.edit("openai_compatible", "https://stored.test/v1")
    draft.use_anonymous()
    draft.select_default("old")
    menu = AsyncMock(side_effect=["api", "responses", None])
    monkeypatch.setattr(connection, "choose", menu)
    assert not await connection.edit_connection(draft, "openai_compatible")
    assert draft.requires_reselection and draft.connection().api_type == "responses"
    assert "OPENAI_COMPATIBLE_BASE_URL" in str(menu.await_args_list)
    assert "patches" in str(menu.await_args_list)
    assert "OpenAI Compatible" in str(menu.await_args_list)


class Terminal(DummyOutput):
    def __init__(self) -> None:
        self.text = ""

    def write(self, data: str) -> None:
        self.text += data


@pytest.mark.parametrize("term", ["dumb", "unknown", "xterm-256color"])
async def test_mask_and_skip(monkeypatch: pytest.MonkeyPatch, term: str) -> None:
    monkeypatch.setenv("TERM", term)
    secret = "masked-sample"
    terminal = Terminal()
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=terminal):
        pipe.send_text(secret + "\r")
        assert await connection.read_field("API key", secret=True) == secret
        pipe.send_text("\x1b")
        assert await connection.read_field("API key", secret=True) is None
    draft = SetupDraft(InfraConfig())
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    draft.edit("openai")
    draft.set_key(secret)
    provider = connect(draft.connection())
    test = AsyncMock()
    monkeypatch.setattr(probe, "test_connection", test)
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=terminal):
        pipe.send_text("\x1b[B\r")
        assert await probe.offer_test(provider, "m")
    terminal_output = terminal.text
    calls_on_skip = test.await_count
    assert secret not in terminal_output and calls_on_skip == 0
    assert "cost" in terminal_output


async def test_retry_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    draft = SetupDraft(InfraConfig())
    draft.edit("ollama")
    draft.use_anonymous()
    provider = connect(draft.connection())
    menu = AsyncMock(side_effect=["test", "test", "back"])
    test = AsyncMock(side_effect=[ProbeResult("auth_error", "Check key"), ProbeResult("ok", "OK")])
    monkeypatch.setattr(probe, "choose", menu)
    monkeypatch.setattr(probe, "test_connection", test)
    assert await probe.offer_test(provider, "m")
    assert "Check key" in str(menu.await_args_list[1])
    assert not await probe.offer_test(provider, "m")
    assert test.await_count == 2
    test.assert_awaited_with(provider, "m", confirmed=True)


@pytest.mark.parametrize("name", ["openai_compatible", "openai", "ollama"])
async def test_invalid_override(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    variable = f"{name.upper()}_BASE_URL"
    monkeypatch.setenv(variable, "https://user:private@host.test/v1")
    menu = AsyncMock(return_value="back")
    monkeypatch.setattr(connection, "choose", menu)
    assert not await connection.edit_connection(SetupDraft(InfraConfig()), name)
    menu.assert_awaited_once()
    assert menu.await_args
    assert variable in menu.await_args.args[0]
    assert "private" not in str(menu.await_args)
    assert menu.await_args.args[1] == [("back", "Back")]
