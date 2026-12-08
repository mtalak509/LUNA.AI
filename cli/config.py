"""Process-local CLI preferences and the active conversation selector."""

from __future__ import annotations

from core.config import LUNA_HOME

CLI_ROOT = LUNA_HOME / "cli"
state: dict = {"perm": "act", "dec": "accept_all", "projects": None}
