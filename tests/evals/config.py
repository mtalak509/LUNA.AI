"""Private, process-local settings for the live evaluation suite."""

from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.config import InfraConfig, ProviderSettings, provider_defaults


class EvalSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).with_name("evals.env"),
        env_prefix="EVAL_",
        extra="ignore",
        str_strip_whitespace=True,
        str_min_length=1,
        hide_input_in_errors=True,
    )

    provider: Literal["openai", "openrouter"]
    agent_model: str
    judge_model: str
    api_key: SecretStr

    @field_validator("api_key")
    @classmethod
    def validate_key(cls, key: SecretStr) -> SecretStr:
        value = key.get_secret_value().strip()
        if not value:
            raise ValueError("EVAL_API_KEY is empty")
        return SecretStr(value)

    @model_validator(mode="after")
    def validate_models(self) -> Self:
        if self.provider == "openai" and ("/" in self.agent_model or "/" in self.judge_model):
            raise ValueError(
                "OpenAI requires direct model IDs without a provider prefix. "
                "Check EVAL_AGENT_MODEL and EVAL_JUDGE_MODEL, including the root .env."
            )
        if self.agent_model == self.judge_model:
            raise ValueError("EVAL_AGENT_MODEL and EVAL_JUDGE_MODEL must differ")
        return self

    def connection(self) -> ProviderSettings:
        settings = provider_defaults(self.provider)
        return settings.model_copy(
            update={
                "credential_url": settings.base_url,
                "api_key": self.api_key,
                "credential_source": "environment",
                "allow_environment": False,
            }
        )

    def agent_config(self) -> InfraConfig:
        settings = self.connection()
        return InfraConfig(
            default_model=settings.bind(self.agent_model),
            providers={self.provider: settings},
        )


@cache
def eval_settings() -> EvalSettings:
    try:
        return EvalSettings()
    except ValidationError as exc:
        raise RuntimeError(
            "Check tests/evals/evals.env or the EVAL_* environment variables. "
            f"See tests/evals/evals.env.example.\n{exc}"
        ) from None
