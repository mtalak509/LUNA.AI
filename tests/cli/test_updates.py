import threading
import time

import httpx
import pytest
import respx

from cli import banner, updates

_REGISTRY = "https://registry.npmjs.org/luna-core/latest"
_REAL_LATEST = updates._latest


@pytest.mark.parametrize(
    "current,version,expected",
    [
        ("0.4.9", "0.4.10", "v0.4.10"),
        ("1.0.0-rc.2", "1.0.0", "v1.0.0"),
        ("1.0.0+build", "1.0.0+next", None),
        ("1.0.0", "1.2.0-beta.1", None),
        ("1.0.0", "0.99.0", None),
        ("1.0.0", "01.1.0", None),
        ("unknown", "2.0.0", None),
        ("1.0.0", "2.0.0\n", None),
        ("1.0.0", "1.0.0", None),
    ],
)
def test_release(monkeypatch, current, version, expected):
    monkeypatch.setattr(updates, "_latest", lambda: {"version": version})
    assert updates.check(current) == expected


@pytest.mark.parametrize(
    "data",
    [
        None,
        {},
        {"version": 2},
        {"tag_name": "v2.0.0"},
        ["2.0.0"],
    ],
)
def test_unusable(monkeypatch, data):
    monkeypatch.setattr(updates, "_latest", lambda: data)
    assert updates.check("1.0.0") is None


def test_slow_check(monkeypatch, capsys):
    release = threading.Event()
    done = threading.Event()

    def slow():
        release.wait(2)
        done.set()
        return {"version": "2.0.0"}

    monkeypatch.setattr(updates, "_latest", slow)
    monkeypatch.setattr(updates, "TIMEOUT", 0.03)
    start = time.monotonic()
    assert updates.check("1.0.0") is None
    assert time.monotonic() - start < 0.5
    release.set()
    assert done.wait(1)
    assert not capsys.readouterr().out


@pytest.mark.parametrize("welcome", [True, False])
def test_startup(monkeypatch, welcome):
    calls = []

    def latest():
        calls.append(1)
        return {"version": "9.0.0"}

    monkeypatch.setattr(updates, "_latest", latest)
    text = banner.startup_banner(welcome=welcome).plain
    assert calls == [1]
    assert text.startswith(
        banner.build_banner().plain
        + "Update available: v9.0.0 · npm install -g luna-core@latest\nDownload: https://github.com/mtalak509/LUNA.AI/releases/latest\n"
    )
    assert text.endswith("Let’s set up your LUNA.") == welcome


def _use_registry(monkeypatch):
    monkeypatch.setattr(updates, "_latest", _REAL_LATEST)


@respx.mock
@pytest.mark.parametrize(
    "current,payload,expected",
    [
        ("1.0.0", {"version": "2.0.0"}, "v2.0.0"),
        ("1.0.0", {"version": "v2.0.0"}, "v2.0.0"),
        ("1.0.0", {"version": "1.0.0"}, None),
        ("1.0.0", {"version": "0.9.0"}, None),
        ("1.0.0", {"version": "2.0.0-rc.1"}, None),
        ("1.0.0-rc.1", {"version": "1.0.0"}, "v1.0.0"),
    ],
)
def test_registry_versions(monkeypatch, current, payload, expected):
    _use_registry(monkeypatch)
    route = respx.get(_REGISTRY).mock(return_value=httpx.Response(200, json=payload))
    assert updates.check(current) == expected
    assert route.called


@respx.mock
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"{"),
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json={"name": "luna-core"}),
        httpx.Response(200, json={"version": None}),
        httpx.Response(404, json={"error": "not_found"}),
        httpx.Response(500, text="unavailable"),
    ],
)
def test_registry_unusable_response(monkeypatch, response):
    _use_registry(monkeypatch)
    respx.get(_REGISTRY).mock(return_value=response)
    assert updates.check("1.0.0") is None


@respx.mock
@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("offline"),
        httpx.TimeoutException("timed out"),
        httpx.ReadTimeout("read timed out"),
    ],
)
def test_registry_network_error(monkeypatch, error):
    _use_registry(monkeypatch)
    respx.get(_REGISTRY).mock(side_effect=error)
    assert updates.check("1.0.0") is None
