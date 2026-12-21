"""CLI preferences and the active conversation selector."""

from __future__ import annotations

import tempfile
import tomllib
from pathlib import Path

import tomli_w

from core.config import LUNA_HOME

CLI_ROOT = LUNA_HOME / "cli"
DISPLAY_MODES = ("compact", "full")
state: dict = {"perm": "act", "dec": "accept_all", "projects": None, "display": "compact"}


def _settings() -> dict:
    try:
        with (CLI_ROOT / "setting.toml").open("rb") as file:
            return tomllib.load(file)
    except (FileNotFoundError, ValueError):
        return {}


def load_display() -> str:
    try:
        value = _settings().get("display_mode")
    except OSError:
        return "compact"
    return value if value in DISPLAY_MODES else "compact"


def save_display(mode: str) -> None:
    settings = _settings()
    settings["display_mode"] = mode
    with tempfile.NamedTemporaryFile(dir=CLI_ROOT, delete=False) as file:
        temp = Path(file.name)
    try:
        temp.write_bytes(tomli_w.dumps(settings).encode())
        temp.replace(CLI_ROOT / "setting.toml")
    finally:
        temp.unlink(missing_ok=True)
