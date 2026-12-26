import os
import runpy
import sys
import tarfile
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


@pytest.mark.parametrize(
    "system,machine", [("linux", "arm64"), ("darwin", "x86_64"), ("win32", "x86")]
)
def test_unsupported_hosts(system: str, machine: str) -> None:
    from scripts.build_standalone import target

    with pytest.raises(ValueError):
        target(system, machine)


def test_wheel_version_comes_from_metadata(tmp_path: Path) -> None:
    from scripts.build_standalone import wheel_version

    path = tmp_path / "luna_agent-0.0.1.whl"
    with ZipFile(path, "w") as wheel:
        wheel.writestr("luna_agent-1.2.3.dist-info/METADATA", "Name: luna-agent\nVersion: 1.2.3\n")
    assert wheel_version(path) == "1.2.3"


@pytest.mark.parametrize(
    "platform,exe,suffix", [("linux-x64", "luna", "tar.gz"), ("win32-x64", "luna.exe", "zip")]
)
def test_archive_round_trip(tmp_path: Path, platform: str, exe: str, suffix: str) -> None:
    from scripts.build_standalone import package

    payload = tmp_path / "luna"
    payload.mkdir()
    (payload / exe).write_bytes(b"binary")
    (payload / exe).chmod(0o755)
    if platform == "linux-x64" and os.name == "posix":
        (payload / "link").symlink_to("luna")
    output = tmp_path / "dist"
    archive = package(payload, output, platform, "1.2.3")
    assert archive.name == f"luna-1.2.3-{platform}.{suffix}"
    assert (output / "luna" / exe).read_bytes() == b"binary"
    if (payload / "link").exists():
        assert (output / "luna/link").readlink() == Path("luna")
        assert os.access(output / "luna/luna", os.X_OK)
        with tarfile.open(archive) as tar:
            assert {item.name for item in tar} == {"luna/luna", "luna/link"}
            for item in tar.getmembers():
                assert (item.uid, item.gid, item.uname, item.gname) == (0, 0, "", "")
    (output / "stale").touch()
    with pytest.raises(FileExistsError):
        package(payload, output, platform, "1.2.3")


@pytest.mark.skipif(os.name != "posix", reason="Linux archive")
@pytest.mark.parametrize("link", ["/etc/hosts", "../outside", "missing", "../luna/luna"])
def test_unsafe_links(tmp_path: Path, link: str) -> None:
    from scripts.build_standalone import package

    payload = tmp_path / "luna"
    payload.mkdir()
    (payload / "luna").touch(mode=0o755)
    (tmp_path / "outside").touch()
    (payload / "link").symlink_to(link)
    with pytest.raises(ValueError):
        package(payload, tmp_path / "dist", "linux-x64", "1.2.3")


@pytest.mark.parametrize(
    "name",
    [
        "other/file",
        "luna/../escape",
        "/luna/file",
        "luna/.env.example",
        "luna/_internal/core/app/server.py",
        "luna/.luna/config.toml",
        "luna/tests/data",
    ],
)
def test_invalid_payload_members(name: str) -> None:
    from scripts.build_standalone import check_member

    with pytest.raises(ValueError):
        check_member(name)


def test_dispatch_before_cli_import(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = Path(__file__).resolve().parents[1] / "scripts/frozen_entry.py"
    monkeypatch.setitem(sys.modules, "cli.app", None)
    helper = SimpleNamespace(run_frozen_helper=lambda args: 42 if args == ["payload"] else 1)
    monkeypatch.setitem(sys.modules, "core.agent.shell._windows_bootstrap", helper)
    monkeypatch.setattr(sys, "argv", ["luna.exe", "--luna-shell-helper", "payload"])
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(entry), run_name="__main__")
    assert exit_info.value.code == 42


def test_runtime_module_names_are_distinct_from_user_files() -> None:
    from scripts.build_standalone import check_modules

    check_modules(" requests.sessions\n pygments.lexers.web\n openai.resources.evals\n")
    for name in (
        "qdrant_client",
        "deepeval.metrics",
        "core.agent.tools.rag_tools",
        "core.app.server",
    ):
        with pytest.raises(ValueError):
            check_modules(f" {name}\n")


def test_setup_distribution() -> None:
    from scripts.build_standalone import freeze_args

    args = freeze_args()
    collected = {args[i + 1] for i, arg in enumerate(args) if arg == "--collect-submodules"}
    metadata = {args[i + 1] for i, arg in enumerate(args) if arg == "--copy-metadata"}
    assert {"langchain_anthropic", "anthropic", "httpx2"} <= collected
    assert {"langchain-anthropic", "anthropic", "httpx2"} <= metadata


@pytest.mark.parametrize("output", [b"/sessions", b"/sessions /setup project-sentinel"])
def test_smoke_rejects_missing_setup_or_leaked_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, output: bytes
) -> None:
    from scripts import build_standalone

    def launch(*args: object, **kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(returncode=0, stdout=b"v1.0.0\n" + output, stderr=b"")

    monkeypatch.setattr(build_standalone.subprocess, "run", launch)
    with pytest.raises(RuntimeError):
        build_standalone.smoke_test(tmp_path, tmp_path, "1.0.0")


def test_windows_timezone_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.build_standalone import freeze_args

    monkeypatch.setattr(sys, "platform", "win32")
    args = freeze_args()
    assert "win32timezone" in [
        args[i + 1] for i, arg in enumerate(args) if arg == "--hidden-import"
    ]


def test_standalone_requires_init_procedure() -> None:
    from scripts.build_standalone import PROMPTS

    assert "core/procedures/init_memory.ru.md" in PROMPTS
