"""Offline npm distribution contract. No network, credentials or user installation."""

import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.pack_npm import pack, unpack


def fixture(root: Path, version: str, target: str = "linux-x64") -> Path:
    source = root / version
    payload = source / "luna"
    support = payload / "_internal"
    support.mkdir(parents=True)
    (support / "data").write_text("resource")
    info = support / f"luna_agent-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Name: luna-agent\nVersion: {version}\n")
    (source / ".env").write_text("MUST_NOT_SHIP")
    if target == "linux-x64":
        exe = payload / "luna"
        exe.write_text(
            "#!/usr/bin/env node\n"
            "console.log(JSON.stringify([process.cwd(), process.argv.slice(2), "
            "require('fs').readFileSync(0, 'utf8'), '" + version + "']));\n"
            "console.error('native stderr'); process.exitCode = 17;\n"
        )
        exe.chmod(0o755)
        path = source / f"luna-{version}-{target}.tar.gz"
        with tarfile.open(path, "w:gz") as archive:
            archive.add(payload, "luna")
    else:
        (payload / "luna.exe").write_bytes(b"stub")
        path = source / f"luna-{version}-{target}.zip"
        with ZipFile(path, "w") as archive:
            for member in payload.rglob("*"):
                if member.is_file():
                    archive.write(member, member.relative_to(source))
    report = {"archive": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    (source / "report.json").write_text(json.dumps(report))
    return source


def test_reject_wrong_digest_and_version(tmp_path):
    src = fixture(tmp_path, "1.2.3")
    with pytest.raises(ValueError):
        unpack(src, tmp_path / "wrong", "1.2.4")
    next(src.glob("*.tar.gz")).write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA"):
        unpack(src, tmp_path / "bad", "1.2.3")


def test_windows_layout(tmp_path):
    src = fixture(tmp_path, "1.2.3", "win32-x64")
    dest = tmp_path / "extract"
    assert unpack(src, dest, "1.2.3") == "win32-x64"
    assert (dest / "luna/luna.exe").is_file()


@pytest.mark.skipif(
    not shutil.which("npm")
    or not shutil.which("node")
    or sys.platform != "linux"
    or platform.machine() != "x86_64",
    reason="Requires Linux x64, npm and Node",
)
def test_local_global_upgrade_rollback(tmp_path, monkeypatch):
    home = tmp_path / "user"
    profile = home / ".luna"
    profile.mkdir(parents=True)
    for name in ("config.toml", ".env", "sessions/history"):
        path = profile / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("preserved")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("npm_config_cache", str(tmp_path / "cache"))
    prefix = tmp_path / "prefix"
    project = tmp_path / "тест с пробелами"
    project.mkdir()
    builds = {}
    for version in ("1.2.3", "1.2.4"):
        output = tmp_path / ("out-" + version)
        pack(fixture(tmp_path, version), output, version)
        builds[version] = sorted(output.glob("*.tgz"))
        assert len(builds[version]) == 2
        for package in builds[version]:
            with tarfile.open(package) as archive:
                assert not any(".env" in name for name in archive.getnames())
                meta = json.load(archive.extractfile("package/package.json"))
                assert meta["version"] == version and meta["private"]
                assert meta["repository"] == {
                    "type": "git",
                    "url": "git+https://github.com/mtalak509/LUNA.AI.git",
                }
                if "bin" in meta:
                    assert meta["bin"] == {"luna": "bin/luna.cjs"}
                    assert meta["name"] == "luna-core"
                    assert meta["optionalDependencies"] == {
                        "luna-core-linux-x64": version,
                        "luna-core-windows-x64": version,
                    }
                else:
                    assert meta["name"] == "luna-core-linux-x64"
                    assert meta["os"] == ["linux"] and meta["cpu"] == ["x64"]
                    assert archive.getmember("package/luna/luna").mode & 0o111
    for version in ("1.2.3", "1.2.4", "1.2.3"):
        subprocess.run(
            [
                "npm",
                "install",
                "-g",
                "--offline",
                "--ignore-scripts",
                "--no-audit",
                "--prefix",
                prefix,
                *builds[version],
            ],
            cwd=project,
            check=True,
            timeout=45,
        )
        proc = subprocess.run(
            [prefix / "bin/luna", "setup", "two words", "&&"],
            cwd=project,
            text=True,
            input="hello",
            capture_output=True,
            timeout=15,
        )
        assert proc.returncode == 17, proc.stderr
        assert json.loads(proc.stdout) == [
            str(project),
            ["setup", "two words", "&&"],
            "hello",
            version,
        ]
        assert proc.stderr.strip() == "native stderr"
        assert all(
            (profile / n).read_text() == "preserved"
            for n in ("config.toml", ".env", "sessions/history")
        )


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
@pytest.mark.parametrize(
    ("target", "version", "message"),
    [
        ("freebsd", None, "Unsupported platform freebsd-x64"),
        ("linux", None, "--include=optional"),
        ("linux", "1.0.1", "Expected @example/luna-linux-x64@1.0.0"),
        ("win32", "1.0.0", "luna.exe"),
    ],
)
def test_launcher_diagnostics(tmp_path, target, version, message):
    root = tmp_path / "launcher"
    (root / "bin").mkdir(parents=True)
    shutil.copyfile(Path(__file__).parents[1] / "npm/luna.cjs", root / "bin/luna.cjs")
    manifest = {
        "name": "@example/luna",
        "optionalDependencies": {
            "@example/luna-linux-x64": "1.0.0",
            "@example/luna-windows-x64": "1.0.0",
        },
    }
    (root / "package.json").write_text(json.dumps(manifest))
    if version:
        system = "windows" if target == "win32" else target
        name = f"@example/luna-{system}-x64"
        directory = root / "node_modules" / name
        directory.mkdir(parents=True)
        (directory / "package.json").write_text(json.dumps({"name": name, "version": version}))
    js = (
        f"Object.defineProperty(process,'platform',{{value:'{target}'}});"
        "Object.defineProperty(process,'arch',{value:'x64'});"
        "require('./bin/luna.cjs');"
    )
    result = subprocess.run(
        ["node", "-e", js], cwd=root, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 1
    assert message in result.stderr
