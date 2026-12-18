import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from core.providers.catalog import CatalogError, ModelsCatalog


@pytest.mark.asyncio
@pytest.mark.parametrize("etag", [None, "tag"])
async def test_revalidate(tmp_path, etag):
    now = datetime.now(UTC)
    model = {
        "id": "exact-id",
        "modalities": {"input": ["text"], "output": ["text"]},
        "tool_call": True,
    }
    payload = {"openai": {"models": {"exact-id": model, "alias": model}}}
    calls = []

    def respond(request):
        assert "authorization" not in request.headers
        calls.append(request.headers.get("if-none-match"))
        if len(calls) > 1 and calls[-1]:
            return httpx.Response(304)
        return httpx.Response(200, json=payload, headers={"ETag": etag} if etag else {})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        catalog = ModelsCatalog(tmp_path, client, lambda: now)
        before = await catalog.load()
        assert before.supports("openai", "exact-id")
        assert not before.supports("openai", "alias")
        now += timedelta(hours=23)
        await catalog.load()
        assert len(calls) == 1
        now += timedelta(hours=1)
        after = await catalog.load()
        if etag:
            assert after.last_updated_at == before.last_updated_at
        await catalog.load(refresh=True)
        assert calls == [None, etag, etag]
        path = tmp_path / "cache/models.dev/catalog.json"
        path.write_text(json.dumps({}))
        await catalog.load()
        assert calls[-1] is None
        path.unlink()
        await catalog.load()
        assert calls[-1] is None


@pytest.mark.asyncio
async def test_unusable_304(tmp_path):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(304))
    ) as client:
        with pytest.raises(CatalogError, match="Retry"):
            await ModelsCatalog(tmp_path, client).load()


@pytest.mark.asyncio
async def test_invalid_refresh_retains_last_valid_snapshot(tmp_path):
    model = {"modalities": {"input": ["text"], "output": ["text"]}, "tool_call": True}
    entries = {
        "ok": model,
        "deprecated": dict(model, status="deprecated"),
        "unknown": {},
        "no-tools": dict(model, tool_call=False),
        "output-only": dict(model, modalities={"input": ["image"], "output": ["text"]}),
    }
    data = {"openai": {"models": {k: dict(v, id=k) for k, v in entries.items()}}}
    responses = iter([httpx.Response(200, json=data), httpx.Response(200, content=b"{")])
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: next(responses)),
        headers={"Authorization": "sample"},
    ) as client:
        catalog = ModelsCatalog(tmp_path, client)
        fresh = await catalog.load()
        assert fresh.models == {("openai", "ok")}
        stale = await catalog.load(refresh=True)
        assert stale.models == fresh.models
        assert stale.warning
        assert not (await catalog.load()).warning


@pytest.mark.asyncio
async def test_interrupted_replace(tmp_path, monkeypatch):
    import core.providers.catalog as module

    payload = {"openai": {"models": {}}}
    responses = iter(
        [
            httpx.Response(200, json=payload),
            httpx.Response(200, json={**payload, "other": {"models": {}}}),
            httpx.Response(503),
        ]
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: next(responses))
    ) as client:
        catalog = ModelsCatalog(tmp_path, client)
        original = await catalog.load()
        write = module._write

        def fail_metadata(path, raw):
            if path.name == "metadata.json":
                raise OSError("interrupted")
            write(path, raw)

        monkeypatch.setattr(module, "_write", fail_metadata)
        assert (await catalog.load(refresh=True)).warning
        recovered = await ModelsCatalog(tmp_path, client).load()
        assert recovered.warning
        assert recovered.last_updated_at == original.last_updated_at


@pytest.mark.asyncio
@pytest.mark.parametrize("etag", ["é", "tag\nvalue", " tag", "tag ", "", " "])
async def test_invalid_cached_etag(tmp_path, etag):
    headers = []

    def respond(request):
        headers.append(request.headers.get("if-none-match"))
        return httpx.Response(200, json={"openai": {"models": {}}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        catalog = ModelsCatalog(tmp_path, client)
        await catalog.load()
        path = catalog.directory / "metadata.json"
        meta = json.loads(path.read_bytes())
        meta["etag"] = etag
        path.write_text(json.dumps(meta))
        await catalog.load()
        assert headers == [None, None]
