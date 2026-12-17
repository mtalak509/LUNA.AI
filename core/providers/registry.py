"""Resolve immutable session destinations against one effective settings snapshot."""

from core.config import InfraConfig, ModelBinding, ProviderId, ProviderSettings
from core.providers.anthropic import AnthropicProvider
from core.providers.base import BaseProvider
from core.providers.ollama import OllamaProvider
from core.providers.openai import OpenAIProvider
from core.providers.openai_compatible import CompatibleProvider
from core.providers.openrouter import OpenRouterProvider

_PROVIDERS: dict[ProviderId, type[BaseProvider]] = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "openai_compatible": CompatibleProvider,
    "ollama": OllamaProvider,
    "openrouter": OpenRouterProvider,
}


def connect(settings: ProviderSettings) -> BaseProvider:
    if settings.credential_url != settings.base_url:
        raise ValueError("Choose credentials for this endpoint in setup")
    if not settings.api_key and (
        settings.provider not in ("ollama", "openai_compatible")
        or settings.credential_source != "anonymous"
    ):
        raise ValueError("Configure the provider API key in setup")
    return _PROVIDERS[settings.provider](settings)


def resolve(cfg: InfraConfig, binding: ModelBinding) -> BaseProvider:
    settings = cfg.providers.get(binding.provider)
    if settings is None or settings.bind(binding.model_id) != binding:
        raise ValueError("Restore the session connection in setup or start a new session")
    return connect(settings)
