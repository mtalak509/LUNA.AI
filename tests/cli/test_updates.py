import threading
import time

import pytest

from cli import banner, updates


@pytest.mark.parametrize(
    "current,tag,expected",
    [
        ("0.4.9", "v0.4.10", "v0.4.10"),
        ("1.0.0-rc.2", "1.0.0", "v1.0.0"),
        ("1.0.0+build", "v1.0.0+next", None),
        ("1.0.0", "v1.2.0-beta.1", None),
        ("1.0.0", "v0.99.0", None),
        ("1.0.0", "v01.1.0", None),
        ("unknown", "v2.0.0", None),
        ("1.0.0", "v2.0.0\n", None),
    ],
)
def test_release(monkeypatch, current, tag, expected):
    monkeypatch.setattr(updates, "_latest", lambda: {"tag_name": tag})
    assert updates.check(current) == expected


@pytest.mark.parametrize(
    "data",
    [
        None,
        {},
        {"tag_name": 2},
        {"draft": True, "tag_name": "v2.0.0"},
        {"prerelease": True, "tag_name": "v2.0.0"},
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
        return {"tag_name": "v2.0.0"}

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
        return {"tag_name": "v9.0.0"}

    monkeypatch.setattr(updates, "_latest", latest)
    text = banner.startup_banner(welcome=welcome).plain
    assert calls == [1]
    assert text.startswith(
        banner.build_banner().plain
        + "Update available: v9.0.0 · npm install -g luna-core@latest\nDownload: https://github.com/mtalak509/LUNA.AI/releases/latest\n"
    )
    assert text.endswith("Let’s set up your LUNA.") == welcome
