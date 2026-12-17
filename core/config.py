"""User configuration snapshot for a turn."""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from typing import Annotated, Any, Literal, Self, get_args
from urllib.parse import urlsplit

import tomli_w
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.credentials import credential_text, read_credentials, scoped_key
from core.settings_store import commit_settings, revision, settings_lock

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


ProviderId = Literal["openai", "anthropic", "openrouter", "ollama", "openai_compatible"]
ApiType = Literal["responses", "messages", "chat_completions"]
FORMAT = "luna.config.v2"


def normalize_url(value: str) -> str:
    url = urlsplit(value)
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or url.port == 0
        or not re.fullmatch(r"(?:[\w.-]+|\[[0-9a-fA-F:.]+\])(?::[0-9]+)?", url.netloc)
        or any(c in value for c in "?#\\")
        or any(c.isspace() or not c.isprintable() for c in value)
    ):
        raise ValueError("Expected an HTTP(S) API root without credentials, query or fragment")
    return value.rstrip("/")


Endpoint = Annotated[str, AfterValidator(normalize_url)]
_DEFAULTS: dict[ProviderId, tuple[str, ApiType]] = {
    "openai": ("https://api.openai.com/v1", "responses"),
    "anthropic": ("https://api.anthropic.com", "messages"),
    "openrouter": ("https://openrouter.ai/api/v1", "chat_completions"),
    "ollama": ("http://localhost:11434", "chat_completions"),
}


class _Endpoint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    provider: ProviderId
    base_url: Endpoint
    api_type: ApiType

    @model_validator(mode="after")
    def validate_protocol(self) -> Self:
        if self.provider == "openai_compatible":
            if self.api_type == "messages":
                raise ValueError("Unsupported compatible API type")
        elif self.api_type != _DEFAULTS[self.provider][1]:
            raise ValueError("Unsupported provider API type")
        return self


class ModelBinding(_Endpoint):
    model_id: str = Field(pattern=r"\S")


class ProviderSettings(_Endpoint):
    api_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    credential_source: Literal["file", "environment", "anonymous"] = "anonymous"
    credential_url: Endpoint | None = None
    allow_environment: bool = True

    def bind(self, model_id: str) -> ModelBinding:
        return ModelBinding(
            provider=self.provider,
            base_url=self.base_url,
            api_type=self.api_type,
            model_id=model_id,
        )


def provider_defaults(provider: ProviderId) -> ProviderSettings:
    if provider not in _DEFAULTS:
        raise ValueError("Specify an API root for OpenAI Compatible")
    url, protocol = _DEFAULTS[provider]
    return ProviderSettings(provider=provider, base_url=url, api_type=protocol)


class InfraConfig(BaseModel):
    """Effective settings for a single turn, with stored connections kept for setup."""

    default_model: ModelBinding | None = None
    providers: dict[ProviderId, ProviderSettings] = Field(default_factory=dict)
    stored_providers: dict[ProviderId, ProviderSettings] = Field(default_factory=dict, exclude=True)

    active_sources: dict[ProviderId, tuple[str, ...]] = Field(default_factory=dict, exclude=True)
    revision: bytes = Field(default=b"", repr=False, exclude=True)
    preferences: dict[str, Any] = Field(default_factory=dict, repr=False, exclude=True)

    # Legacy runtime fields until the agent switches to bound models.
    gpustack: GPUStackSettings = Field(default_factory=GPUStackSettings, exclude=True)
    openrouter: OpenRouterSettings = Field(default_factory=OpenRouterSettings, exclude=True)
    ollama: OllamaSettings = Field(default_factory=OllamaSettings, exclude=True)
    http: HTTPSettings = Field(default_factory=HTTPSettings)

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
    with settings_lock(LUNA_HOME):
        return _get_config()


def _get_config() -> InfraConfig:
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
    if "LLM_PROVIDER" in env:
        settings["LLM_PROVIDER"] = env["LLM_PROVIDER"]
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


def _stored_connection(provider: ProviderId, data: dict[str, Any]) -> ProviderSettings:
    if provider not in get_args(ProviderId) or not isinstance(data, dict):
        raise ValueError("Invalid provider")
    if "api_key" in data or "provider" in data:
        raise ValueError("Invalid provider field")
    defaults = (
        {"api_type": "chat_completions"}
        if provider == "openai_compatible"
        else provider_defaults(provider).model_dump(exclude={"provider"})
    )
    return ProviderSettings.model_validate({**defaults, **data, "provider": provider})


def _effective_connection(
    stored: ProviderSettings, env: dict[str, str], credentials: dict[str, str]
) -> ProviderSettings:
    prefix = stored.provider.upper()
    url = normalize_url(env.get(f"{prefix}_BASE_URL", stored.base_url))
    effective = stored.model_copy(update={"base_url": url})
    return effective.model_copy(update={"api_key": scoped_key(effective, env, credentials)})


def _reject_credentials(value: object) -> None:
    if isinstance(value, dict):
        for name, child in value.items():
            if name.lower().endswith(("api_key", "password", "secret", "token", "api-key")):
                raise ValueError("Store credentials outside config.toml")
            _reject_credentials(child)
    elif isinstance(value, list):
        for item in value:
            _reject_credentials(item)


def load_settings(home: Path) -> InfraConfig:
    """Load v2 settings without importing legacy providers or changing the default."""
    with settings_lock(home):
        return _load_settings(home)


def _load_settings(home: Path) -> InfraConfig:
    prefs = _preferences(home)
    if "format" in prefs and prefs["format"] != FORMAT:
        raise ValueError("Unsupported config.toml format")
    if "format" not in prefs:
        _reject_credentials(prefs)
        allowed = {"enabled_tools", "llm_provider", "rag_enabled", "embedding", "qdrant"}
        if prefs.keys() - allowed - _TURN_GROUPS.keys():
            raise ValueError("Unknown legacy config.toml section")
        for name, group in _TURN_GROUPS.items():
            section = prefs.get(name, {})
            retired = {"embedding_model", "embed_keep_alive"} if name == "ollama" else set()
            if not isinstance(section, dict) or section.keys() - (
                (group.model_fields.keys() - {"api_key"}) | retired
            ):
                raise ValueError(f"Invalid [{name}] section in config.toml")
    elif prefs.keys() - {"format", "enabled_tools", "http", "providers", "default_model"}:
        raise ValueError("Unknown config.toml section")
    env = dict(os.environ)
    credentials = read_credentials(home) if (home / ".env").exists() else {}
    try:
        http = prefs.get("http", {})
        if not isinstance(http, dict) or http.keys() - HTTPSettings.model_fields.keys():
            raise ValueError("Invalid HTTP settings")
        values: dict[str, Any] = {
            key: env.get(f"HTTP_{key.upper()}", value) for key, value in http.items()
        }
        providers = prefs.get("providers", {})
        if not isinstance(providers, dict):
            raise ValueError("Invalid providers")
        stored = {name: _stored_connection(name, data) for name, data in providers.items()}
        effective = {
            name: _effective_connection(item, env, credentials) for name, item in stored.items()
        }
        sources = {}
        for name, item in effective.items():
            prefix = name.upper()
            sources[name] = tuple(
                variable
                for variable, active in (
                    (f"{prefix}_BASE_URL", True),
                    (f"{prefix}_API_KEY", item.api_key is not None and item.allow_environment),
                )
                if active and variable in env
            )
        return InfraConfig(
            revision=revision(home),
            preferences=prefs,
            active_sources=sources,
            http=HTTPSettings(**values),
            enabled_tools=prefs.get("enabled_tools"),
            default_model=prefs.get("default_model"),
            stored_providers=stored,
            providers=effective,
            gpustack=GPUStackSettings.model_construct(),
            ollama=OllamaSettings.model_construct(),
            openrouter=OpenRouterSettings.model_construct(),
        )
    except ValueError:
        raise ValueError("Invalid user settings in config.toml or environment") from None


def require_default(cfg: InfraConfig) -> ModelBinding:
    binding = cfg.default_model
    if binding is not None:
        connection = cfg.providers.get(binding.provider)
        if connection and binding == connection.bind(binding.model_id):
            anonymous = (
                binding.provider in ("ollama", "openai_compatible")
                and connection.credential_source == "anonymous"
                and connection.credential_url == connection.base_url
            )
            if anonymous or connection.api_key:
                return binding
    raise ValueError("Configure a default model and credentials with luna setup")


class SetupDraft:
    """Pending edits. Only connection() yields a connection ready for discovery."""

    def __init__(self, settings: InfraConfig) -> None:
        self.revision = settings.revision
        self.legacy = "format" not in settings.preferences
        self._preferences = settings.preferences
        self._stored = settings.stored_providers.copy()
        self._effective = settings.providers.copy()
        self.default_model = settings.default_model
        self.key_changes: dict[str, SecretStr | None] = {}
        self._selected: ProviderId | None = None
        self._previously_authorized = set(settings.providers)
        self._detached = {
            p for p, item in self._effective.items() if item.credential_url != item.base_url
        }

    @property
    def requires_reselection(self) -> bool:
        binding = self.default_model
        if not binding:
            return False
        current = self._effective.get(binding.provider)
        return current is None or current.bind(binding.model_id) != binding

    @property
    def _provider(self) -> ProviderId:
        if self._selected is None:
            raise ValueError("Choose a provider")
        return self._selected

    @property
    def credential_state(self) -> str:
        p = self._provider
        return "detached" if p in self._detached else self._effective[p].credential_source

    def edit(
        self, provider: ProviderId, base_url: str | None = None, api_type: ApiType | None = None
    ) -> ProviderSettings:
        previous = self._effective.get(provider)
        data = self._stored[provider].model_dump(exclude={"provider"}) if previous else {}
        if base_url is not None:
            data["base_url"] = base_url
        if api_type is not None:
            data["api_type"] = api_type
        stored = _stored_connection(provider, data)
        prefix = provider.upper()
        url = normalize_url(os.environ.get(f"{prefix}_BASE_URL", stored.base_url))
        if previous is None or previous.base_url != url:
            self._detached.add(provider)
            stored = stored.model_copy(update={"credential_url": None})
            effective = stored.model_copy(update={"base_url": url})
        else:
            effective = previous.model_copy(update={"api_type": stored.api_type})
        self._stored[provider] = stored
        self._effective[provider] = effective
        self._selected = provider
        return effective

    def _authorize(
        self, source: Literal["file", "environment", "anonymous"], key: SecretStr | None = None
    ) -> None:
        p = self._provider
        current = self._effective[p]
        name = f"{p.upper()}_API_KEY"
        if source == "anonymous" and p not in ("ollama", "openai_compatible"):
            raise ValueError("API key required")
        if source == "environment" and not os.environ.get(name):
            raise ValueError(f"Set {name} first")
        # Typing a fresh key after an address change does not authorize forwarding
        # a previous environment credential, even after the next restart.
        allow_env = source == "environment" or (
            source == "file"
            and name not in os.environ
            and (
                p not in self._previously_authorized
                or (p not in self._detached and current.allow_environment)
            )
        )
        stored = self._stored[p].model_copy(
            update={
                "credential_source": source,
                "credential_url": current.base_url,
                "allow_environment": allow_env,
            }
        )
        credentials = {name: key.get_secret_value()} if key else {}
        effective = _effective_connection(stored, dict(os.environ), credentials)
        if effective.base_url != current.base_url:
            raise ValueError("Environment changed. Reopen setup.")
        self.key_changes[name] = key
        self._stored[p] = stored
        self._effective[p] = effective
        self._detached.discard(p)
        self._previously_authorized.add(p)

    def set_key(self, key: str) -> None:
        if not key.strip() or not key.isprintable():
            raise ValueError("Invalid API key")
        self._authorize("file", SecretStr(key))

    def use_environment(self) -> None:
        self._authorize("environment")

    def use_anonymous(self) -> None:
        self._authorize("anonymous")

    def connection(self) -> ProviderSettings:
        item = self.edit(self._provider)
        if self.credential_state == "detached" or (
            not item.api_key and item.credential_source != "anonymous"
        ):
            raise ValueError("Choose credentials for this endpoint")
        return item

    def select_default(self, model_id: str) -> None:
        self.default_model = self.connection().bind(model_id)

    def remove(self, provider: ProviderId) -> None:
        if self.default_model and self.default_model.provider == provider:
            raise ValueError("Select another default before removing this provider")
        del self._stored[provider]
        del self._effective[provider]
        self._detached.discard(provider)
        self.key_changes[f"{provider.upper()}_API_KEY"] = None
        if self._selected == provider:
            self._selected = None

    def serialize_credentials(self, raw: bytes) -> bytes:
        return credential_text(raw, self.key_changes)

    def serialize(self) -> bytes:
        for provider, stored in self._stored.items():
            url = normalize_url(os.environ.get(f"{provider.upper()}_BASE_URL", stored.base_url))
            if url != self._effective[provider].base_url:
                raise ValueError("Environment changed. Reopen setup.")
        if self.requires_reselection:
            raise ValueError("Please select a model for this connection")
        if self._detached:
            raise ValueError("Choose credentials for the changed endpoint")
        prefs = {k: v for k, v in self._preferences.items() if k in ("enabled_tools", "http")}
        prefs["format"] = FORMAT
        prefs["providers"] = {
            p: item.model_dump(exclude={"provider"}, exclude_none=True)
            for p, item in self._stored.items()
        }
        if self.default_model:
            prefs["default_model"] = self.default_model.model_dump()
        return tomli_w.dumps(prefs).encode()


def save_settings(home: Path, draft: SetupDraft) -> InfraConfig:
    commit_settings(home, draft)
    return load_settings(home)
