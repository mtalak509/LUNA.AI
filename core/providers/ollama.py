import httpx

from core.providers.base import BaseProvider, ModelInfo, contains, records


class OllamaProvider(BaseProvider):
    timeout = 60

    @property
    def api_root(self) -> str:
        return self.settings.base_url.removesuffix("/v1") + "/v1"

    async def _discover(self, client: httpx.AsyncClient, refresh: bool) -> list[ModelInfo]:
        root = self.api_root.removesuffix("/v1") + "/api"
        payload = await self._fetch(client, root + "/tags")
        result = []
        seen = set()
        for item in records(payload, "models"):
            name = item.get("name")
            if not isinstance(name, str) or not name.strip() or name in seen:
                continue
            seen.add(name)
            info = await self._fetch(client, root + "/show", json={"model": name})
            capabilities = info.get("capabilities")
            if contains(capabilities, "completion") and contains(capabilities, "tools"):
                result.append(ModelInfo(name, name))
        return result
