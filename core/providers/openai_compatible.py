from typing import Any

import httpx

from core.providers.base import BaseProvider, ModelInfo, contains, records


class CompatibleProvider(BaseProvider):
    def supports(self, item: dict[str, Any]) -> bool:
        modes = item.get("modalities")
        return (
            item.get("tool_call") is True
            and isinstance(modes, dict)
            and contains(modes.get("input"), "text")
            and contains(modes.get("output"), "text")
        ) or self._router_support(item)

    @staticmethod
    def _router_support(item: dict[str, Any]) -> bool:
        arch = item.get("architecture")
        return (
            isinstance(arch, dict)
            and contains(arch.get("input_modalities"), "text")
            and contains(arch.get("output_modalities"), "text")
            and contains(item.get("supported_parameters"), "tools")
        )

    async def _discover(self, client: httpx.AsyncClient, refresh: bool) -> list[ModelInfo]:
        payload = await self._fetch(client, self.api_root + "/models")
        result = []
        for item in records(payload):
            name = item.get("id")
            if isinstance(name, str) and name.strip() and self.supports(item):
                label = item.get("name")
                result.append(ModelInfo(name, label if isinstance(label, str) and label else name))
        return result
