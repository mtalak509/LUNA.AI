"""Read provider keys through a handle to an owner-only credentials file."""

from __future__ import annotations

import os
import tomllib
from io import StringIO
from pathlib import Path
from typing import TYPE_CHECKING

from dotenv.parser import parse_stream
from pydantic import SecretStr

from core.settings_store import read_private, settings_lock

if TYPE_CHECKING:
    from core.config import ProviderSettings


def credential_text(raw: bytes, changes: dict[str, SecretStr | None]) -> bytes:
    try:
        text = raw.decode()
    except UnicodeError:
        raise ValueError("Invalid credentials file") from None
    lines = []
    for item in parse_stream(StringIO(text)):
        if item.error:
            raise ValueError("Invalid credentials file")
        if not item.key or item.key.upper() not in changes:
            lines.append(item.original.string)
    result = "".join(lines)
    for name, key in changes.items():
        if key is not None:
            if result and not result.endswith("\n"):
                result += "\n"
            escaped = key.get_secret_value().replace("\\", "\\\\").replace("'", "\\'")
            result += f"{name}='{escaped}'\n"
    return result.encode()


def read_credentials(home: Path) -> dict[str, str]:
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = credential_text(read_private(home / ".env"), {})
    return {
        item.key.upper(): item.value
        for item in parse_stream(StringIO(raw.decode()))
        if item.key and item.value is not None
    }


def scoped_key(
    settings: ProviderSettings, env: dict[str, str], credentials: dict[str, str]
) -> SecretStr | None:
    if settings.credential_url != settings.base_url or settings.credential_source == "anonymous":
        return None
    name = f"{settings.provider.upper()}_API_KEY"
    key = env.get(name) if settings.allow_environment else None
    if key is None and settings.credential_source == "file":
        key = credentials.get(name)
    return SecretStr(key) if key else None


def resolve_key(settings: ProviderSettings, home: Path) -> SecretStr | None:
    if settings.credential_source == "anonymous":
        return None
    with settings_lock(home):
        path = home / "config.toml"
        if not path.exists():
            return None
        try:
            with path.open("rb") as stream:
                stored = tomllib.load(stream)["providers"][settings.provider]
            if (
                stored.get("credential_source") != settings.credential_source
                or stored.get("credential_url", "").rstrip("/") != settings.base_url
                or stored.get("allow_environment", True) != settings.allow_environment
            ):
                return None
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        env = dict(os.environ)
        url = env.get(
            f"{settings.provider.upper()}_BASE_URL", stored.get("base_url", settings.base_url)
        )
        if not isinstance(url, str) or url.rstrip("/") != settings.base_url:
            return None
        return scoped_key(settings, env, read_credentials(home))
