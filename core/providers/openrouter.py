from typing import Any

from core.providers.openai_compatible import CompatibleProvider


class OpenRouterProvider(CompatibleProvider):
    def supports(self, item: dict[str, Any]) -> bool:
        return self._router_support(item)
