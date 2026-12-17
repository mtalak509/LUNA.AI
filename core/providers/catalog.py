"""Local cache of model capabilities from models.dev."""

import hashlib
import json
import os
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx

SOURCE = "https://models.dev/api.json"


class CatalogError(RuntimeError):
    """Discovery can be retried when a usable catalog becomes available."""


@dataclass(frozen=True)
class CatalogSnapshot:
    models: frozenset[tuple[str, str]]
    last_checked_at: datetime
    last_updated_at: datetime
    warning: str | None = None

    def supports(self, provider: str, model_id: str) -> bool:
        return (provider, model_id) in self.models


def _models(payload: bytes) -> frozenset[tuple[str, str]]:
    data = json.loads(payload)
    if not isinstance(data, dict) or not data:
        raise ValueError("Invalid catalog")
    supported = set()
    for provider, entry in data.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("models"), dict):
            raise ValueError("Invalid provider record")
        if entry.get("id", provider) != provider:
            continue
        for name, model in entry["models"].items():
            if not isinstance(model, dict) or model.get("id") != name:
                continue
            modes = model.get("modalities")
            if (
                isinstance(modes, dict)
                and all(
                    isinstance(modes.get(k), list) and "text" in modes[k]
                    for k in ("input", "output")
                )
                and model.get("tool_call") is True
                and model.get("status") != "deprecated"
            ):
                supported.add((provider, name))
    return frozenset(supported)


def _write(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
    try:
        name.write_bytes(raw)
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


class ModelsCatalog:
    def __init__(
        self,
        home: Path,
        client: httpx.AsyncClient,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.directory = home / "cache" / "models.dev"
        self.client = client
        self.clock = clock

    def _cached(self) -> tuple[CatalogSnapshot, bytes, str | None]:
        raw = (self.directory / "catalog.json").read_bytes()
        meta = json.loads((self.directory / "metadata.json").read_bytes())
        if (
            not isinstance(meta, dict)
            or meta["source"] != SOURCE
            or meta["sha256"] != hashlib.sha256(raw).hexdigest()
        ):
            raise ValueError("Invalid cache pair")
        checked, updated = (
            datetime.fromisoformat(meta[key]) for key in ("last_checked_at", "last_updated_at")
        )
        etag = meta["etag"]
        if (
            checked.utcoffset() != timedelta(0)
            or updated.utcoffset() != timedelta(0)
            or (etag is not None and not isinstance(etag, str))
        ):
            raise ValueError("Invalid cache metadata")
        return CatalogSnapshot(_models(raw), checked, updated), raw, etag

    async def load(self, *, refresh: bool = False) -> CatalogSnapshot:
        now = self.clock().astimezone(UTC)
        try:
            cached, raw, etag = self._cached()
        except (ValueError, TypeError, OSError, KeyError):
            cached, raw, etag = None, b"", None
        if (
            cached
            and not refresh
            and timedelta(0) <= now - cached.last_checked_at < timedelta(days=1)
        ):
            return cached
        headers = {"If-None-Match": etag} if etag else {}
        try:
            response = await self.client.send(
                httpx.Request("GET", SOURCE, headers=headers), auth=None, follow_redirects=False
            )
            if response.status_code == 304 and cached and etag:
                snapshot = replace(cached, last_checked_at=now)
            else:
                response.raise_for_status()
                raw = response.content
                snapshot = CatalogSnapshot(_models(raw), now, now)
                etag = response.headers.get("etag")
                _write(self.directory / "catalog.json", raw)
            metadata = dict(
                source=SOURCE,
                etag=etag,
                sha256=hashlib.sha256(raw).hexdigest(),
                last_checked_at=now.isoformat(),
                last_updated_at=snapshot.last_updated_at.isoformat(),
            )
            _write(self.directory / "metadata.json", json.dumps(metadata).encode())
            return snapshot
        except (ValueError, OSError, httpx.HTTPError):
            if cached:
                return replace(cached, warning="Using stale models.dev data. Retry to refresh.")
            raise CatalogError("Could not load models.dev data. Retry discovery.") from None
