"""CLI banner version follows the checkout being run, not a stale editable snapshot."""

from __future__ import annotations

import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from cli import banner
from cli.banner import PackageNotFoundError

REPO = Path(__file__).resolve().parents[2]


def _pyproject_version() -> str:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    version = data["project"]["version"]
    assert isinstance(version, str)
    return version


def test_entry_point_version_matches_pyproject_outside_checkout(tmp_path: Path) -> None:
    """The `luna` script does not put the repo on sys.path, so egg-info is invisible.

    The editable dist-info snapshot stays at the version from the last install.
    The banner must still report the version of the checkout it is running.
    """
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    result = subprocess.run(
        [sys.executable, "-c", "from cli.banner import get_version; print(get_version())"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == _pyproject_version()


def test_checkout_version_reads_project_version(tmp_path: Path) -> None:
    package = tmp_path / "cli"
    package.mkdir()
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "luna-agent"\nversion = "9.9.9"\n',
        encoding="utf-8",
    )
    assert banner._checkout_version(package) == "9.9.9"


def test_checkout_version_skips_missing_or_dynamic_version(tmp_path: Path) -> None:
    package = tmp_path / "cli"
    package.mkdir()
    assert banner._checkout_version(package) is None
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "luna-agent"\ndynamic = ["version"]\n',
        encoding="utf-8",
    )
    assert banner._checkout_version(package) is None


def test_installed_copy_uses_package_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(banner, "_checkout_version", lambda _package_dir: None)
    monkeypatch.setattr(banner, "version", lambda _name: "1.2.3")
    assert banner.get_version() == "1.2.3"


def test_missing_package_metadata_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(banner, "_checkout_version", lambda _package_dir: None)

    def _missing(_name: str) -> str:
        raise PackageNotFoundError

    monkeypatch.setattr(banner, "version", _missing)
    assert banner.get_version() == "0.0.0+dev"


def test_welcome_banner_without_checkout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(banner, "__file__", str(tmp_path / "cli" / "banner.py"))
    monkeypatch.setattr(banner, "version", lambda _name: "1.2.3")
    text = banner.build_banner(welcome=True).plain
    assert text.startswith(banner.build_banner().plain)
    assert "v1.2.3" in text
    assert "Welcome to LUNA" in text and "Let’s set up your LUNA." in text


@pytest.mark.parametrize("welcome", [False, True])
def test_logo_and_version_use_terminal_yellow(welcome: bool) -> None:
    text = banner.build_banner(welcome=welcome)
    (logo,) = text.spans
    assert logo.style == "yellow"
    assert text.plain[logo.start : logo.end] == banner.build_banner().plain
    assert text.plain[logo.end :].strip().startswith("Welcome") == welcome
