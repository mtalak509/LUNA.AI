import json

import httpx
import pytest
import respx
from pydantic import SecretStr

from core import config
from core.config import ProviderSettings, provider_defaults
from core.providers.registry import connect


@pytest.mark.parametrize("name", ["openai", "anthropic"])
async def test_all_pages_exact_catalog(name, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LUNA_HOME", tmp_path)
    settings = provider_defaults(name)
    adapter = connect(
        settings.model_copy(
            update={"api_key": SecretStr("scoped"), "credential_url": settings.base_url}
        )
    )
    root = settings.base_url + ("/v1" if name == "anthropic" else "")
    with respx.mock as router:
        catalog = router.get("https://models.dev/api.json").respond(
            json={
                name: {
                    "models": {
                        "eligible": {
                            "id": "eligible",
                            "tool_call": True,
                            "modalities": {"input": ["text"], "output": ["text"]},
                        }
                    }
                }
            }
        )
        pages = router.get(root + "/models").mock(
            side_effect=[
                httpx.Response(
                    200, json={"data": [{"id": "unknown"}], "has_more": True, "last_id": "unknown"}
                ),
                httpx.Response(
                    200, json={"data": [{"id": "eligible"}, {"id": "eligible"}], "has_more": False}
                ),
            ]
        )
        assert [item.id for item in await adapter.list_models(refresh=True)] == ["eligible"]
        cursor = "after_id" if name == "anthropic" else "after"
        assert pages.calls[1].request.url.params[cursor] == "unknown"
        assert "scoped" not in str(catalog.calls[0].request.headers.raw)
        assert "scoped" in str(pages.calls[0].request.headers.raw)


@pytest.mark.parametrize("name", ["openrouter", "openai_compatible"])
async def test_explicit_modalities_and_tools(name):
    root = "https://host/prefix"
    adapter = connect(
        ProviderSettings(
            provider=name,
            base_url=root,
            credential_url=root,
            api_type="chat_completions",
            api_key=SecretStr("scoped"),
        )
    )
    evidence = {
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
        "supported_parameters": ["tools"],
    }
    eligible = {"id": "eligible", **evidence}
    with respx.mock as router:
        router.get(root + "/models").respond(
            json={
                "data": [
                    eligible,
                    eligible,
                    {"id": "unknown"},
                    {**evidence, "id": "deprecated", "status": "deprecated"},
                    {**evidence, "id": "missing", "architecture": {}},
                    {**evidence, "id": "unsupported", "supported_parameters": []},
                ]
            }
        )
        assert [item.id for item in await adapter.list_models()] == ["eligible"]


async def test_ollama_capabilities():
    root = "http://local/prefix/v1"
    adapter = connect(
        ProviderSettings(
            provider="ollama", base_url=root, credential_url=root, api_type="chat_completions"
        )
    )
    with respx.mock as router:
        router.get("http://local/prefix/api/tags").respond(
            json={"models": [{"name": "eligible"}, {"name": "unknown"}]}
        )
        show = router.post("http://local/prefix/api/show").mock(
            side_effect=[
                httpx.Response(200, json={"capabilities": ["completion", "tools"]}),
                httpx.Response(200, json={"capabilities": ["completion"]}),
            ]
        )
        assert [item.id for item in await adapter.list_models()] == ["eligible"]
        assert json.loads(show.calls[0].request.content) == {"model": "eligible"}


async def test_empty_and_redirect():
    settings = provider_defaults("openrouter")
    adapter = connect(
        settings.model_copy(
            update={"credential_url": settings.base_url, "api_key": SecretStr("scoped")}
        )
    )
    with respx.mock as router:
        router.get(settings.base_url + "/models").mock(
            side_effect=[
                httpx.Response(200, json={"data": []}),
                httpx.Response(302, headers={"Location": "https://other.invalid/"}),
            ]
        )
        assert await adapter.list_models() == []
        with pytest.raises(RuntimeError):
            await adapter.list_models()
        assert len(router.calls) == 2
