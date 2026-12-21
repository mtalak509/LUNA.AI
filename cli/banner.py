"""CLI banner and the release version printed under it."""

from __future__ import annotations

import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from rich.text import Text

from cli import updates


def _checkout_version(package_dir: Path) -> str | None:
    """`[project].version` when `package_dir` is the checkout next to pyproject.toml.

    An editable install freezes the version into dist-info at install time, and the
    `luna` script does not put the repo on sys.path, so that snapshot is what
    `importlib.metadata` returns until the next install. The checkout's
    pyproject.toml is the version a reinstall would stamp.
    """
    pyproject = package_dir.parent / "pyproject.toml"
    try:
        text = pyproject.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    project = data.get("project")
    if not isinstance(project, dict):
        return None
    found = project.get("version")
    if isinstance(found, str) and found:
        return found
    return None


def get_version() -> str:
    """Version of the luna-agent package this process is running.

    A checkout (editable install or `python -m cli` from the repo) reports
    `[project].version` from the adjacent pyproject.toml. A regular install
    reports the version recorded in the installed package metadata.
    """
    found = _checkout_version(Path(__file__).resolve().parent)
    if found is not None:
        return found
    try:
        return version("luna-agent")
    except PackageNotFoundError:
        return "0.0.0+dev"


def startup_banner(*, welcome: bool = False) -> Text:
    return build_banner(welcome=welcome, update=updates.check(get_version()))


def build_banner(*, welcome: bool = False, update: str | None = None) -> Text:
    """Style the logo and version together, leaving the greeting unstyled."""
    banner = """
    ██╗     ██╗   ██╗███╗   ██╗ █████╗          
    ██║     ██║   ██║████╗  ██║██╔══██╗         
    ██║     ██║   ██║██╔██╗ ██║███████║         
    ██║     ██║   ██║██║╚██╗██║██╔══██║         
    ███████╗╚██████╔╝██║ ╚████║██║  ██║         
    ╚══════╝ ╚═════╝ ╚═╝  ╚═══╝╚═╝  ╚═╝         
                                                
    █████╗  ██████╗ ███████╗███╗   ██╗████████╗
    ██╔══██╗██╔════╝ ██╔════╝████╗  ██║╚══██╔══╝
    ███████║██║  ███╗█████╗  ██╔██╗ ██║   ██║   
    ██╔══██║██║   ██║██╔══╝  ██║╚██╗██║   ██║   
    ██║  ██║╚██████╔╝███████╗██║ ╚████║   ██║   
    ╚═╝  ╚═╝ ╚═════╝ ╚══════╝╚═╝  ╚═══╝   ╚═╝
    """
    text = Text()
    text.append(f"{banner}\n    v{get_version()}\n", style="yellow")
    if update:
        text.append("Update available: ", style="dim")
        text.append(update, style="bold green")
        text.append(" · npm install -g luna-core@latest\n", style="dim")
        text.append(f"Download: {updates.RELEASES}\n", style="dim")
    if welcome:
        text.append("\nWelcome to LUNA\nLet’s set up your LUNA.")
    return text
