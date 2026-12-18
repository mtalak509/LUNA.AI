from langchain_anthropic import ChatAnthropic

from core.providers.base import AccountProvider


class AnthropicProvider(AccountProvider):
    cursor = "after_id"

    @property
    def api_root(self) -> str:
        return self.settings.base_url + "/v1"

    def headers(self) -> dict[str, str]:
        key = self.settings.api_key
        assert key
        return {"x-api-key": key.get_secret_value(), "anthropic-version": "2023-06-01"}

    def build_model(self, model_id: str) -> ChatAnthropic:
        assert self.settings.api_key
        return ChatAnthropic(
            model_name=model_id,
            api_key=self.settings.api_key,
            base_url=self.settings.base_url,
            anthropic_proxy=None,
            timeout=self.timeout,
            max_retries=2,
            **self._clients(),
        )
