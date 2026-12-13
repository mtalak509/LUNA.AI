"""User configuration snapshot for a turn."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.credentials import read_credentials

BaseUrl = Annotated[str, AfterValidator(lambda v: v.rstrip("/"))]


# Общие настройки чтения окружения для всех групп.
_ENV = SettingsConfigDict(
    env_file=None,
    env_file_encoding="utf-8",
    extra="ignore",  # лишние переменные окружения не валят старт
    case_sensitive=False,
)


LUNA_HOME = Path.home() / ".luna"


class GPUStackSettings(BaseSettings):
    """LLM через GPUStack / vLLM по OpenAI-совместимому протоколу (ChatOpenAI)."""

    model_config = SettingsConfigDict(**_ENV, env_prefix="GPUSTACK_")

    base_url: BaseUrl = "http://localhost:8080/v1"
    api_key: str = Field(default="", repr=False)
    llm_model: str = "qwen3.6-35b-a3b-awq-4bit"

    timeout: int = 120
    retries: int = 2


class OpenRouterSettings(BaseSettings):
    """LLM через OpenRouter (OpenAI-совместимый API, Chat Completions).

    Публичный шлюз к множеству моделей под одним ключом. В отличие от GPUStack
    работает по Chat Completions, а не Responses API (см. `build_chat_model`).
    """

    model_config = SettingsConfigDict(**_ENV, env_prefix="OPENROUTER_")

    base_url: BaseUrl = "https://openrouter.ai/api/v1"
    api_key: str = Field(default="", repr=False)
    llm_model: str = "qwen/qwen3-235b-a22b"

    timeout: int = 120
    retries: int = 2


class OllamaSettings(BaseSettings):
    """LLM через Ollama. Выступает в качестве fallback для GPUStack."""

    model_config = SettingsConfigDict(**_ENV, env_prefix="OLLAMA_")

    base_url: BaseUrl = "http://localhost:11434"
    api_key: str = Field(default="", repr=False)
    llm_model: str = "qwen3.6-35b-a3b-awq-4bit"
    timeout: int = 60
    retries: int = 2


class HTTPSettings(BaseSettings):
    """Дефолты транспорта для BaseHTTPClient."""

    model_config = SettingsConfigDict(**_ENV, env_prefix="HTTP_")

    timeout_s: float = 30.0  # ← HTTP_TIMEOUT_S
    retries: int = 3  # ← HTTP_RETRIES
    backoff_base_s: float = 0.5  # ← HTTP_BACKOFF_BASE_S


class InfraConfig(BaseSettings):
    """Корневой инфраструктурный конфиг. Композиция доменных групп.

    Использование:
        from core.config import get_config
        cfg = get_config()
        cfg.gpustack.base_url, cfg.http.timeout_s
    """

    model_config = _ENV

    gpustack: GPUStackSettings = Field(default_factory=GPUStackSettings)
    openrouter: OpenRouterSettings = Field(default_factory=OpenRouterSettings)
    ollama: OllamaSettings = Field(default_factory=OllamaSettings)
    http: HTTPSettings = Field(default_factory=HTTPSettings)

    # Выбор LLM-провайдера для сборки чат-модели (build_chat_model).
    llm_provider: Literal["gpustack", "openrouter", "ollama"] = Field(
        default="openrouter", validation_alias="LLM_PROVIDER"
    )

    enabled_tools: list[str] | None = None

    @field_validator("enabled_tools")
    @classmethod
    def filter_retired_tools(cls, tools: list[str] | None) -> list[str] | None:
        # An empty allowlist must stay empty even when all its tools were retired.
        if tools is None:
            return None
        retired = {"knowledge_base_search", "knowledge_base_get_reference"}
        return [name for name in tools if name not in retired]


_TURN_GROUPS: dict[str, type[BaseSettings]] = {
    "gpustack": GPUStackSettings,
    "openrouter": OpenRouterSettings,
    "ollama": OllamaSettings,
    "http": HTTPSettings,
}


def _preferences(home: Path) -> dict[str, Any]:
    path = home / "config.toml"
    try:
        with path.open("rb") as stream:
            return tomllib.load(stream)
    except FileNotFoundError:
        return {}
    except (tomllib.TOMLDecodeError, UnicodeError):
        raise ValueError(f"Invalid TOML in {path}") from None


def get_config() -> InfraConfig:
    """Read turn settings once, without mutating the environment or reading the CWD."""
    prefs = _preferences(LUNA_HOME)
    credentials = read_credentials(LUNA_HOME)
    env = {key.upper(): value for key, value in os.environ.items()}
    # Ignore pre-migration settings without rewriting the user's config.
    for key in ("rag_enabled", "embedding", "qdrant"):
        prefs.pop(key, None)
    ollama = prefs.get("ollama")
    if isinstance(ollama, dict):
        ollama.pop("embedding_model", None)
        ollama.pop("embed_keep_alive", None)
    scalar_keys = {"llm_provider"}
    if prefs.keys() - (_TURN_GROUPS.keys() | scalar_keys | {"enabled_tools"}):
        raise ValueError("Unknown section in ~/.luna/config.toml")
    settings = {
        key.upper(): env.get(key.upper(), prefs[key]) for key in scalar_keys if key in prefs
    }
    if "enabled_tools" in prefs:
        settings["enabled_tools"] = prefs["enabled_tools"]
    try:
        for name, group in _TURN_GROUPS.items():
            section = prefs.get(name, {})
            if not isinstance(section, dict) or section.keys() - group.model_fields.keys():
                raise ValueError(f"Invalid [{name}] section in ~/.luna/config.toml")
            if "api_key" in section:
                raise ValueError(f"Store {name.upper()}_API_KEY in ~/.luna/.env")
            values = dict(section)
            for field in group.model_fields:
                variable = f"{name}_{field}".upper()
                if variable in env:
                    values[field] = env[variable]
                elif field == "api_key" and variable in credentials:
                    values[field] = credentials[variable]
            settings[name] = group(**values)
        return InfraConfig(**settings)
    except ValidationError as error:
        field_name = ".".join(str(part) for part in error.errors()[0]["loc"]).lower()
        raise ValueError(
            f"Invalid user setting for {field_name}; check config.toml and environment"
        ) from None
