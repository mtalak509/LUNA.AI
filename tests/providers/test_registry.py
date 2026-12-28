import json

import anthropic
import httpx
import httpx2
import openai
import pytest
import respx
from langchain_anthropic import ChatAnthropic
from pydantic import SecretStr

from core.agent.tools.shell_tools import shell
from core.config import InfraConfig, ProviderSettings, provider_defaults
from core.providers.chat_completions import ChatCompletionsChatOpenAI
from core.providers.registry import connect, resolve
from core.providers.responses import ResponsesChatOpenAI


@pytest.mark.parametrize(
    "name,root,protocol,path,expected",
    [
        ("openai", "https://api.openai.com/v1", "responses", "/responses", ResponsesChatOpenAI),
        ("anthropic", "https://api.anthropic.com", "messages", "/v1/messages", ChatAnthropic),
        (
            "openrouter",
            "https://openrouter.ai/api/v1",
            "chat_completions",
            "/chat/completions",
            ChatCompletionsChatOpenAI,
        ),
        (
            "ollama",
            "http://local/prefix/v1",
            "chat_completions",
            "/chat/completions",
            ChatCompletionsChatOpenAI,
        ),
        (
            "ollama",
            "http://local/prefix",
            "chat_completions",
            "/v1/chat/completions",
            ChatCompletionsChatOpenAI,
        ),
        (
            "openai_compatible",
            "https://local/prefix",
            "responses",
            "/responses",
            ResponsesChatOpenAI,
        ),
        (
            "openai_compatible",
            "https://local/v1",
            "chat_completions",
            "/chat/completions",
            ChatCompletionsChatOpenAI,
        ),
    ],
)
async def test_provider_contract(name, root, protocol, path, expected, monkeypatch):
    for var in (
        "OPENAI_API_KEY",
        "OPENAI_ADMIN_KEY",
        "OPENAI_ORG_ID",
        "OPENAI_PROJECT_ID",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_API_KEY",
    ):
        monkeypatch.setenv(var, "official-key")
    for var in (
        "OPENAI_API_BASE",
        "OPENAI_BASE_URL",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_API_URL",
        "OPENAI_PROXY",
        "ANTHROPIC_PROXY",
    ):
        monkeypatch.setenv(var, "https://other.invalid")
    monkeypatch.setenv(
        "ANTHROPIC_CUSTOM_HEADERS",
        "X-Private: official-key\nAuthorization: official-key\n"
        "User-Agent: official-key\nanthropic-beta: official-key\n"
        "Accept: official-key\nAccept-Encoding: official-key\n"
        "Content-Type: official-key\nContent-Length: official-key",
    )
    local = name in {"ollama", "openai_compatible"}
    settings = ProviderSettings(
        provider=name,
        base_url=root,
        credential_url=root,
        api_type=protocol,
        api_key=None if local else SecretStr("scoped"),
    )
    model = resolve(
        InfraConfig(providers={name: settings}), settings.bind("vendor/model")
    ).build_model("vendor/model")
    assert type(model) is expected
    transport = httpx2 if name == "anthropic" else httpx
    requests = []

    async def redirect(self, request):
        requests.append(request)
        return transport.Response(307, headers={"Location": "https://other.invalid/"})

    monkeypatch.setattr(transport.AsyncHTTPTransport, "handle_async_request", redirect)
    with pytest.raises((openai.APIStatusError, anthropic.APIStatusError)):
        if name == "anthropic":
            tool = {
                "name": "echo",
                "description": "Echo text",
                "input_schema": {"type": "object", "properties": {}},
            }
            await anext(model.bind_tools([tool]).astream("hello"))
        else:
            await model.ainvoke("hello")
    assert len(requests) == 1
    request = requests[0]
    assert str(request.url) == root + path
    assert json.loads(request.content)["model"] == "vendor/model"
    assert all("official-key" not in v for v in request.headers.values())
    if local:
        assert "authorization" not in request.headers
    elif name == "anthropic":
        assert request.headers["x-api-key"] == "scoped"
        assert request.headers["content-type"] == "application/json"
        assert int(request.headers["content-length"]) == len(request.content)
        payload = json.loads(request.content)
        assert payload["stream"] is True and payload["tools"][0]["name"] == "echo"
    else:
        assert request.headers["authorization"] == "Bearer scoped"


@pytest.mark.parametrize(
    "provider,options,expected",
    [
        ("openai", {}, False),
        ("openai", {"strict": True}, True),
        ("openai_compatible", {}, False),
        ("openai_compatible", {"strict": True}, True),
    ],
)
async def test_responses_tool_schema(provider, options, expected, monkeypatch):
    root = "https://api.openai.com/v1" if provider == "openai" else "https://local/v1"
    settings = ProviderSettings(
        provider=provider,
        base_url=root,
        credential_url=root,
        api_type="responses",
        api_key=SecretStr("scoped"),
    )
    model = connect(settings).build_model("vendor/model")
    requests = []

    async def capture(self, request):
        requests.append(json.loads(request.content))
        return httpx.Response(400, json={"error": {"message": "test request"}})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", capture)
    with pytest.raises(openai.BadRequestError):
        await model.bind_tools([shell], **options).ainvoke("hello")
    (payload,) = requests
    (tool,) = payload["tools"]
    assert tool["name"] == "shell"
    assert tool.get("strict") is expected
    if expected is not True:
        assert tool["parameters"]["required"] == ["action"]


@pytest.mark.parametrize(
    "change",
    [
        {"base_url": "http://new"},
        {"api_type": "responses"},
        {"credential_url": "http://new"},
        {"credential_url": None},
    ],
)
def test_reject_destination_mismatch(change):
    settings = ProviderSettings(
        provider="openai_compatible",
        api_type="chat_completions",
        base_url="http://local",
        credential_url="http://local",
    )
    with pytest.raises(ValueError):
        resolve(
            InfraConfig(providers={"openai_compatible": settings.model_copy(update=change)}),
            settings.bind("id"),
        )


@pytest.mark.parametrize("name", ["openai", "openrouter", "anthropic"])
def test_missing_key(name):
    with pytest.raises(ValueError):
        settings = provider_defaults(name)
        connect(settings.model_copy(update={"credential_url": settings.base_url}))


async def test_client_refuses_new_origin():
    settings = provider_defaults("openai")
    model = connect(
        settings.model_copy(
            update={"credential_url": settings.base_url, "api_key": SecretStr("scoped")}
        )
    ).build_model("id")
    with respx.mock(assert_all_called=False) as router:
        route = router.get("https://other.invalid/").respond(200)
        with pytest.raises(ValueError):
            await model.http_async_client.get("https://other.invalid/")
        assert not route.called


@respx.mock
async def test_nonstreaming_openrouter_response():
    defaults = provider_defaults("openrouter")
    settings = defaults.model_copy(
        update={"api_key": SecretStr("sample"), "credential_url": defaults.base_url}
    )
    model = connect(settings).build_model("vendor/model")
    respx.post(settings.base_url + "/chat/completions").respond(
        json={
            "id": "example",
            "object": "chat.completion",
            "model": "vendor/model",
            "created": 1,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": "ok"},
                }
            ],
        }
    )
    assert (await model.ainvoke("read")).text == "ok"
