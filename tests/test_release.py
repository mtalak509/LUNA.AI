import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.pack_npm import TARGETS, pack
from scripts.release import release_notes, stage, validate_package
from tests.test_pack_npm import fixture


def test_notes_match_exact_release() -> None:
    changelog = "## [Unreleased]\nnext\n## [1.2.3] — today\n### Added\nCLI\n## [1.2.2]\nold"
    assert release_notes("v1.2.3", "1.2.3", changelog) == "### Added\nCLI"
    for tag in ("1.2.3", "v1.2.2", "v1.2.3-rc", "v1.2.3\n"):
        with pytest.raises(ValueError):
            release_notes(tag, "1.2.3", changelog)
    for bad in ("", "## [1.2.3]\n", changelog * 2):
        with pytest.raises(ValueError):
            release_notes("v1.2.3", "1.2.3", bad)


@pytest.mark.skipif(
    sys.platform != "linux" or not all(shutil.which(c) for c in ("npm", "jq", "openssl")),
    reason="Linux release tooling",
)
def test_release_handoff(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for host in TARGETS:
        build = tmp_path / f"build-{host}"
        source = fixture(build, "1.2.3", host).rename(build / "native")
        report = source / "report.json"
        report.write_text(json.dumps({**json.loads(report.read_text()), "commit": "abc"}))
        pack(source, build / "npm", "1.2.3", publishable=True)
    (tmp_path / "build-win32-x64/npm/luna-core-1.2.3.tgz").unlink()
    with pytest.raises(ValueError, match="Wrong build"):
        stage(tmp_path, tmp_path / "bad", "def", "1.2.3", True)
    output = tmp_path / "verified"
    stage(tmp_path, output, "abc", "1.2.3", True)
    for folder, count in (("standalone", 2), ("npm", 3)):
        root = output / folder
        lines = (root / "SHA256SUMS").read_text().splitlines()
        assert len(lines) == count
        for line in lines:
            digest, name = line.split()
            assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest
    npm = output / "npm"
    with pytest.raises(ValueError, match="publication mode"):
        validate_package(npm / "luna-core-1.2.3.tgz", "luna-core", "1.2.3", False)
    validate_package(npm / "luna-core-1.2.3.tgz", "luna-core", "1.2.3", True)

    stub = tmp_path / "npm"
    stub.write_text("""#!/bin/bash
set -eu
if [[ $1 == publish ]]; then
    echo "$2" >> log
    touch "$2.published"
elif [[ $3 == versions ]]; then
    if [[ -e unauthorized ]]; then
        echo '{"error":{"code":"E403"}}'
        exit 1
    elif [[ -e "$2-1.2.3.tgz.published" ]]; then
        echo '["1.2.3"]'
    elif [[ -e "$2.pending" ]]; then
        echo '["0.0.0-stage"]'
    elif [[ $2 == luna-core-linux-x64 ]]; then
        echo '["0.0.0-stage", "0.4.0"]'
    else
        echo '{"error":{"code":"E404"}}'
        exit 1
    fi
else
    file="${2/@/-}.tgz"
    if [[ -e "${2%@*}.pending" ]]; then
        if [[ $(wc -l < waits) -lt 6 ]]; then exit 1; fi
        touch "$file.published"
    fi
    test -e "$file.published" || exit 1
    if [[ -e mismatch ]]; then echo sha512-wrong; exit 0; fi
    echo "sha512-$(openssl dgst -sha512 -binary "$file" | openssl base64 -A)"
fi
""")
    sleep = tmp_path / "sleep"
    sleep.write_text('#!/bin/bash\ntest -e waits || exit 1\necho "$1" >> waits\n')
    sleep.chmod(0o755)
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    command = ["bash", "scripts/publish_npm.sh", str(npm), "1.2.3"]
    (npm / "unauthorized").touch()
    assert subprocess.run(command).returncode != 0
    assert not (npm / "log").exists()
    (npm / "unauthorized").unlink()
    subprocess.run(command, check=True, timeout=15)
    (npm / "luna-core-linux-x64-1.2.3.tgz.published").unlink()
    (npm / "luna-core-linux-x64.pending").touch()
    (npm / "waits").write_text("")
    subprocess.run(command, check=True, timeout=15)
    assert sum(map(int, (npm / "waits").read_text().splitlines())) > 30
    (npm / "mismatch").touch()
    result = subprocess.run(command, capture_output=True, timeout=15)
    assert result.returncode != 0 and b"integrity mismatch" in result.stderr
    (npm / "mismatch").unlink()
    assert (npm / "log").read_text().splitlines() == [
        "./luna-core-linux-x64-1.2.3.tgz",
        "./luna-core-windows-x64-1.2.3.tgz",
        "./luna-core-1.2.3.tgz",
    ]
    (npm / "luna-core-1.2.3.tgz").write_bytes(b"modified")
    assert subprocess.run(command).returncode != 0


@pytest.mark.skipif(sys.platform != "linux" or not shutil.which("jq"), reason="Linux and jq")
def test_public_npm_verification(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    npm = tmp_path / "npm"
    npm.write_text(r"""#!/bin/bash
set -eu
case "$1 $3" in
  "view dist-tags.latest")
    if [[ $2 == luna-core-windows-x64 && -e "$STATE/stale" ]]; then
      echo 1.9.9
    else
      echo 1.10.0
    fi ;;
  "view versions")
    echo '["0.0.0-stage","1.9.9","1.10.0-rc","1.10.0","1.8.0"]' ;;
  "install --prefix")
    echo "$5 $4 $HOME $npm_config_cache" >> "$STATE/log"
    mkdir -p "$4/bin"
    version=1.10.0
    if [[ $5 == luna-core@1.9.9 ]]; then version=1.9.9; fi
    if [[ -e "$STATE/broken" && $5 == luna-core@latest ]]; then version=1.10.01; fi
    printf '#!/bin/bash\ncat >/dev/null\necho v%s\necho /sessions\n' "$version" > "$4/bin/luna"
    chmod +x "$4/bin/luna" ;;
  *) exit 1 ;;
esac
""")
    npm.chmod(0o755)
    monkeypatch.setenv("STATE", str(tmp_path))
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    command = ["bash", "scripts/verify_npm.sh", "v1.10.0"]
    (tmp_path / "stale").touch()
    assert subprocess.run(command, timeout=10).returncode != 0
    log = tmp_path / "log"
    assert not log.exists()
    (tmp_path / "stale").unlink()
    subprocess.run(command, check=True, timeout=10)
    rows = [line.split() for line in log.read_text().splitlines()]
    assert [row[0] for row in rows] == [
        "luna-core",
        "luna-core@1.9.9",
        "luna-core@latest",
        "luna-core@1.9.9",
    ]
    assert rows[1][1:] == rows[2][1:] == rows[3][1:]
    assert set(rows[0][1:]).isdisjoint(rows[1][1:])
    (tmp_path / "broken").touch()
    assert subprocess.run(command, timeout=10).returncode != 0
