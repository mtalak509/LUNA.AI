"""Connection-scoped inference clients and model discovery."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import httpx
import httpx2
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from core import config
from core.config import ProviderSettings
from core.providers.catalog import ModelsCatalog
from core.providers.chat_completions import ChatCompletionsChatOpenAI
from core.providers.history import DefaultHistoryPolicy, HistoryPolicy, ResponsesHistoryPolicy
from core.providers.responses import ResponsesChatOpenAI


@dataclass(frozen=True)
class ModelInfo:
    id: str
    label: str


def records(payload: dict[str, Any], field: str = "data") -> list[dict[str, Any]]:
    items = payload.get(field)
    if not isinstance(items, list):
        raise ValueError("Invalid model list")
    return [
        item
        for item in items
        if isinstance(item, dict)
        and item.get("status") != "deprecated"
        and not item.get("deprecated")
    ]


def contains(values: object, item: str) -> bool:
    return isinstance(values, list) and item in values


class BaseProvider(ABC):
    chat_model_cls: type[ChatOpenAI] = ChatOpenAI
    timeout = 120
    warning: str | None = None

    def __init__(self, settings: ProviderSettings) -> None:
        self.settings = settings

    @property
    def history(self) -> HistoryPolicy:
        if self.settings.api_type == "responses":
            return ResponsesHistoryPolicy()
        return DefaultHistoryPolicy()

    @property
    def api_root(self) -> str:
        return self.settings.base_url

    def headers(self) -> dict[str, str]:
        key = self.settings.api_key
        return {"Authorization": f"Bearer {key.get_secret_value()}"} if key else {}

    def _scope_headers(self, request: httpx.Request | httpx2.Request) -> None:
        root = httpx.URL(self.api_root)
        if (
            request.url.scheme != root.scheme
            or request.url.netloc != root.netloc
            or not request.url.raw_path.startswith(root.raw_path.rstrip(b"/") + b"/")
        ):
            raise ValueError("Request outside the configured provider endpoint")
        # SDK environment overrides can replace even standard headers. Inference
        # sends a buffered JSON body for both regular and streamed responses.
        # The OpenAI SDK checks this flag on response.request before returning to LangChain.
        raw = (
            self.settings.provider != "anthropic"
            and request.headers.get("X-Stainless-Raw-Response") == "true"
        )
        request.headers.clear()
        if raw:
            request.headers["X-Stainless-Raw-Response"] = "true"
        request.headers.update(
            {
                "host": request.url.netloc.decode(),
                "content-type": "application/json",
                "content-length": str(len(request.content)),
                "accept": "application/json, text/event-stream",
                "user-agent": "LUNA",
                **self.headers(),
            }
        )

    async def _scope_async_headers(self, request: httpx.Request | httpx2.Request) -> None:
        self._scope_headers(request)

    def _clients(self) -> dict[str, Any]:
        transport = httpx2 if self.settings.provider == "anthropic" else httpx
        return {
            "http_client": transport.Client(
                trust_env=False, event_hooks={"request": [self._scope_headers]}
            ),
            "http_async_client": transport.AsyncClient(
                trust_env=False, event_hooks={"request": [self._scope_async_headers]}
            ),
        }

    def build_model(self, model_id: str) -> BaseChatModel:
        chat_model_cls = self.chat_model_cls
        if chat_model_cls is ChatOpenAI:
            if self.settings.api_type == "chat_completions":
                chat_model_cls = ChatCompletionsChatOpenAI
            elif self.settings.api_type == "responses":
                chat_model_cls = ResponsesChatOpenAI
        return chat_model_cls(
            model=model_id,
            api_key=self.settings.api_key or SecretStr("EMPTY"),
            base_url=self.api_root,
            openai_proxy=None,
            use_responses_api=self.settings.api_type == "responses",
            timeout=self.timeout,
            max_retries=2,
            **self._clients(),
        )

    async def list_models(self, *, refresh: bool = False) -> list[ModelInfo]:
        self.warning = None
        try:
            async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
                entries = await self._discover(client, refresh)
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Model discovery failed (HTTP {exc.response.status_code})"
            ) from None
        except (httpx.HTTPError, ValueError):
            raise RuntimeError(
                "Cannot load the model list. Check the connection and retry."
            ) from None
        return list({entry.id: entry for entry in entries}.values())

    async def _fetch(self, client: httpx.AsyncClient, url: str, **kwargs: Any) -> dict[str, Any]:
        response = await client.request(
            "POST" if "json" in kwargs else "GET", url, headers=self.headers(), **kwargs
        )
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError("Invalid provider response")
        return result

    @abstractmethod
    async def _discover(self, client: httpx.AsyncClient, refresh: bool) -> list[ModelInfo]: ...


class AccountProvider(BaseProvider):
    cursor = "after"

    async def _discover(self, client: httpx.AsyncClient, refresh: bool) -> list[ModelInfo]:
        snapshot = await ModelsCatalog(config.LUNA_HOME, client).load(refresh=refresh)
        self.warning = snapshot.warning
        result = []
        params: dict[str, str] = {}
        seen = set()
        while True:
            page = await self._fetch(client, self.api_root + "/models", params=params)
            for item in records(page):
                name = item.get("id")
                if (
                    isinstance(name, str)
                    and name.strip()
                    and snapshot.supports(self.settings.provider, name)
                ):
                    result.append(ModelInfo(name, name))
            if page.get("has_more") is not True:
                return result
            last = page.get("last_id")
            if not last and page["data"] and isinstance(page["data"][-1], dict):
                last = page["data"][-1].get("id")
            if not isinstance(last, str) or not last or last in seen:
                raise ValueError("Invalid pagination cursor")
            seen.add(last)
            params = {self.cursor: last}
