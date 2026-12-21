"""A single, time-bounded GitHub release check for the startup banner."""

import re
from concurrent.futures import Future
from threading import Thread

import httpx

TIMEOUT = 1.0
RELEASES = "https://github.com/mtalak509/LUNA.AI/releases/latest"
_API = "https://api.github.com/repos/mtalak509/LUNA.AI/releases/latest"
_NUMBER = r"(?:0|[1-9][0-9]*)"
_IDENTIFIER = rf"(?:{_NUMBER}|[0-9]*[A-Za-z-][A-Za-z0-9-]*)"
_VERSION = re.compile(
    rf"({_NUMBER})\.({_NUMBER})\.({_NUMBER})"
    rf"(?P<pre>-{_IDENTIFIER}(?:\.{_IDENTIFIER})*)?"
    r"(?:\+[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*)?"
)


def _latest() -> object:
    response = httpx.get(_API, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def _newer(current: str, data: object) -> str | None:
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name")
    if not isinstance(tag, str):
        return None
    installed = _VERSION.fullmatch(current)
    version = tag.removeprefix("v")
    latest = _VERSION.fullmatch(version)
    if not installed or not latest or latest["pre"]:
        return None
    # A stable release outranks every prerelease of the same numeric version.
    old = tuple(map(int, installed.groups()[:3]))
    new = tuple(map(int, latest.groups()[:3]))
    if new > old or (new == old and installed["pre"]):
        return "v" + version
    return None


def check(current: str) -> str | None:
    result: Future[str | None] = Future()

    def fetch() -> None:
        try:
            result.set_result(_newer(current, _latest()))
        except Exception:
            result.set_result(None)

    # An executor would wait for blocked DNS during asyncio.run() shutdown.
    try:
        Thread(target=fetch, daemon=True).start()
        return result.result(timeout=TIMEOUT)
    except (RuntimeError, TimeoutError):
        return None
