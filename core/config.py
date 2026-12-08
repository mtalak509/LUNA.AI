"""Process startup settings and the user configuration snapshot for a turn."""

from __future__ import annotations

import os
import stat
import tomllib
from pathlib import Path
from typing import Annotated, Any, Literal

from dotenv import dotenv_values
from pydantic import AfterValidator, BeforeValidator, Field, ValidationError
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BaseUrl = Annotated[str, AfterValidator(lambda v: v.rstrip("/"))]


def _split_csv(v: object) -> object:
    """Принять список как CSV-строку из env (`*` или `a,b,c`), не только как JSON."""
    if isinstance(v, str):
        return [item.strip() for item in v.split(",") if item.strip()]
    return v


# list[str], который читается из env как CSV (`*` или `a,b,c`), а не JSON.
# NoDecode отключает JSON-декод на уровне источника — тогда сырую строку забирает _split_csv.
CsvList = Annotated[list[str], NoDecode, BeforeValidator(_split_csv)]

# Общие настройки чтения окружения для всех групп.
_ENV = SettingsConfigDict(
    env_file=None,
    env_file_encoding="utf-8",
    extra="ignore",  # лишние переменные окружения не валят старт
    case_sensitive=False,
)


# LUNA's home directory — the single fixed on-disk root, shared by both interfaces
# (WEB, CLI) and intentionally NOT env-overridable. Like Claude Code's `~/.claude`,
# `Path.home()` resolves it per-OS (Windows → %USERPROFILE%, *nix → $HOME), keeping OS
# differences in stdlib with no platform branching.
LUNA_HOME = Path.home() / ".luna"


class ServerSettings(BaseSettings):
    """HTTP-сервер (MainAgent внутри контейнера / оркестратор)."""

    model_config = _ENV  # без префикса: HOST / PORT / RELOAD / ALLOWED_ORIGINS

    host: str = "0.0.0.0"
    port: int = 8000
    reload: bool = False
    allowed_origins: CsvList = Field(default_factory=lambda: ["*"])
    root_path: str = ""

    @property
    def session_root(self) -> str:
        """Fixed session root (`~/.luna/sessions`); by design not read from env."""
        return str(LUNA_HOME / "sessions")


class LoggingSettings(BaseSettings):
    model_config = SettingsConfigDict(**_ENV, env_prefix="LOG_")

    level: str = "INFO"  # ← LOG_LEVEL
    to_file: bool = False  # ← LOG_TO_FILE
    file: str = "app.log"  # ← LOG_FILE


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


class EmbeddingSettings(BaseSettings):
    """Embedding-эндпоинт (OpenAI-совместимый `/embeddings`).

    Отдельная группа от `GPUSTACK_*`: LLM и embedding-модель живут на РАЗНЫХ
    серверах с разными ключами — свой base_url и api_key обязательны.
    """

    model_config = SettingsConfigDict(**_ENV, env_prefix="EMBEDDING_")

    base_url: BaseUrl = "http://localhost:8080/v1"  # ← EMBEDDING_BASE_URL
    api_key: str = Field(default="", repr=False)  # ← EMBEDDING_API_KEY
    model: str = "nomic-embed-text-v2-moe:latest"  # ← EMBEDDING_MODEL


class OllamaSettings(BaseSettings):
    """LLM через Ollama. Выступает в качестве fallback для GPUStack."""

    model_config = SettingsConfigDict(**_ENV, env_prefix="OLLAMA_")

    base_url: BaseUrl = "http://localhost:11434"
    api_key: str = Field(default="", repr=False)
    llm_model: str = "qwen3.6-35b-a3b-awq-4bit"
    embedding_model: str = "nomic-embed-text-v2-moe:latest"
    timeout: int = 60
    retries: int = 2
    embed_keep_alive: str = "-1m"


class QdrantSettings(BaseSettings):
    model_config = SettingsConfigDict(**_ENV, env_prefix="QDRANT_")

    host: str = "qdrant"  # ← QDRANT_HOST
    port: int = 6333  # ← QDRANT_PORT
    use_ssl: bool = False  # ← QDRANT_USE_SSL
    prefix: str = ""  # ← QDRANT_PREFIX
    # vector_dimension: int = Field(default=384, validation_alias="VECTOR_DIMENSION")


class HTTPSettings(BaseSettings):
    """Дефолты транспорта для BaseHTTPClient (embedding-endpoint и внешние HTTP-клиенты)."""

    model_config = SettingsConfigDict(**_ENV, env_prefix="HTTP_")

    timeout_s: float = 30.0  # ← HTTP_TIMEOUT_S
    retries: int = 3  # ← HTTP_RETRIES
    backoff_base_s: float = 0.5  # ← HTTP_BACKOFF_BASE_S


class InfraConfig(BaseSettings):
    """Корневой инфраструктурный конфиг. Композиция доменных групп.

    Использование:
        from core.config import get_config
        cfg = get_config()
        cfg.qdrant.host, cfg.gpustack.base_url, cfg.http.timeout_s
    """

    model_config = _ENV

    gpustack: GPUStackSettings = Field(default_factory=GPUStackSettings)
    openrouter: OpenRouterSettings = Field(default_factory=OpenRouterSettings)
    embedding: EmbeddingSettings = Field(default_factory=EmbeddingSettings)
    ollama: OllamaSettings = Field(default_factory=OllamaSettings)
    qdrant: QdrantSettings = Field(default_factory=QdrantSettings)
    http: HTTPSettings = Field(default_factory=HTTPSettings)

    # Выбор LLM-провайдера для сборки чат-модели (build_chat_model). Только LLM —
    # embedding-эндпоинт (EMBEDDING_*) не зависит от этого флага.
    llm_provider: Literal["gpustack", "openrouter", "ollama"] = Field(
        default="openrouter", validation_alias="LLM_PROVIDER"
    )

    # Feature-флаги отключаемых подсистем (проводка сохранена, активация гейтится флагом).
    rag_enabled: bool = Field(default=False, validation_alias="RAG_ENABLED")
    enabled_tools: list[str] | None = None

    @property
    def disabled_features(self) -> set[str]:
        """Подсистемы, вычитаемые из пула тулов при сборке (см. `assemble_pool`)."""
        disabled: set[str] = set()
        if not self.rag_enabled:
            disabled.add("rag")
        return disabled


class ProcessSettings(BaseSettings):
    """Values consumed by the HTTP process before any conversation starts."""

    server: ServerSettings = Field(default_factory=ServerSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)


_TURN_GROUPS = {
    "gpustack": GPUStackSettings,
    "openrouter": OpenRouterSettings,
    "ollama": OllamaSettings,
    "qdrant": QdrantSettings,
    "embedding": EmbeddingSettings,
    "http": HTTPSettings,
}


def _credentials(home: Path) -> dict[str, str]:
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = home / ".env"
    flags = os.O_RDONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags, 0o600), encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"{path} must be a regular file")
        if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError(f"{path} must belong to the current user with mode 0600")
        return {
            k.upper(): v
            for k, v in dotenv_values(stream=stream, interpolate=False).items()
            if v is not None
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
    credentials = _credentials(LUNA_HOME)
    env = {key.upper(): value for key, value in os.environ.items()}
    scalar_keys = {"llm_provider", "rag_enabled"}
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
