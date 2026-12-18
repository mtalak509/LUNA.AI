from unittest.mock import AsyncMock, call

import pytest

from cli.setup import models
from core.config import InfraConfig, ProviderId, SetupDraft
from core.providers.base import BaseProvider, ModelInfo
from core.providers.registry import connect


def configured(name: ProviderId) -> BaseProvider:
    draft = SetupDraft(InfraConfig())
    draft.edit(name, "https://example.test/v1")
    draft.set_key("sample")
    return connect(draft.connection())


@pytest.mark.parametrize("name", ["openrouter", "ollama", "openai_compatible"])
async def test_manual(monkeypatch: pytest.MonkeyPatch, name: ProviderId) -> None:
    provider = configured(name)
    monkeypatch.setattr(provider, "list_models", AsyncMock(side_effect=RuntimeError("offline")))
    menu = AsyncMock(return_value="manual")
    monkeypatch.setattr(models, "choose", menu)
    entry = AsyncMock(return_value="deepseek/deepseek-v4.1-flash-1017")
    monkeypatch.setattr(models, "read_field", entry)
    manual_id = await models.pick_model(provider)
    assert manual_id == "deepseek/deepseek-v4.1-flash-1017"
    assert "unverified" in str(entry.await_args)
    assert "manual" in str(menu.await_args)


@pytest.mark.parametrize("name", ["openai", "anthropic"])
async def test_retry_search_refresh(monkeypatch: pytest.MonkeyPatch, name: ProviderId) -> None:
    provider = configured(name)
    provider.warning = "Stale catalog"
    items = [ModelInfo("back", "Back model"), ModelInfo("other", "Other")]
    listing = AsyncMock(side_effect=[RuntimeError("unavailable"), items, items[::-1]])
    menu = AsyncMock(side_effect=["refresh", "search", "refresh", "model:back"])
    monkeypatch.setattr(provider, "list_models", listing)
    monkeypatch.setattr(models, "choose", menu)
    monkeypatch.setattr(models, "read_field", AsyncMock(return_value="BACK"))
    assert await models.pick_model(provider) == "back"
    assert listing.await_args_list == [call(refresh=False), call(refresh=True), call(refresh=True)]
    assert "manual" not in str(menu.await_args_list)
    assert "Retry" in str(menu.await_args_list[0])
    assert "Stale catalog" in str(menu.await_args)
    assert "other" not in str(menu.await_args)


async def test_manual_back(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = configured("ollama")
    monkeypatch.setattr(provider, "list_models", AsyncMock(return_value=[]))
    menu = AsyncMock(return_value="manual")
    monkeypatch.setattr(models, "choose", menu)
    entry = AsyncMock(return_value="org/typed")
    monkeypatch.setattr(models, "read_field", entry)
    assert await models.pick_model(provider, selected_id="org/typed") == "org/typed"
    assert menu.await_args and entry.await_args
    assert menu.await_args.args[2] == "manual"
    assert entry.await_args.kwargs["default"] == "org/typed"
