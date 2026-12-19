"""Exercise downloaded standalone and npm artifacts with isolated local services."""

import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from scripts.build_standalone import digest, target
from scripts.pack_npm import NAME, TARGETS, native_package_name
from scripts.release import version

WINDOWS = os.name == "nt"


class SmokeServer(BaseHTTPRequestHandler):
    packages: dict[str, Path] = {}

    def do_GET(self) -> None:
        name = self.path.lstrip("/")
        if name.endswith(".tgz"):
            package = self.packages.get(name.removesuffix(".tgz"))
            if not package:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(package.stat().st_size))
            self.end_headers()
            with package.open("rb") as stream:
                shutil.copyfileobj(stream, self.wfile)
            return
        if name not in self.packages:
            self.send_error(404)
            return
        with tarfile.open(self.packages[name]) as archive:
            manifest = json.load(archive.extractfile("package/package.json"))
        url = f"http://127.0.0.1:{self.server.server_port}/{name}.tgz"
        manifest["dist"] = {"tarball": url}
        data = json.dumps(
            {"name": name, "dist-tags": {"latest": version()}, "versions": {version(): manifest}}
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        message = request["messages"][-1]
        if message["role"] == "user":
            command = "Write-Output ('LUNA' + (20+5))" if WINDOWS else "echo LUNA$((20+5))"
            call = {
                "name": "shell",
                "arguments": json.dumps({"action": "run", "command": command}),
            }
            delta = {
                "tool_calls": [{"index": 0, "id": "call1", "type": "function", "function": call}]
            }
            reason = "tool_calls"
        elif message["role"] == "tool" and "LUNA25" in str(message["content"]):
            delta = {"content": "SMOKE_OK"}
            reason = "stop"
        else:
            self.log_error("Unexpected response to local test: %s", message)
            self.send_error(400, "Missing shell result")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for change, finish in [({"role": "assistant", **delta}, None), ({}, reason)]:
            chunk = {
                "id": "chatcmpl-test",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "test",
                "choices": [{"index": 0, "delta": change, "finish_reason": finish}],
            }
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


def exercise(work: Path, url: str, binary: Path) -> None:
    project = work / "Luna проект"
    project.mkdir()
    profile = work / ".luna"
    profile.mkdir()
    (profile / "config.toml").write_text(f"""format = "luna.config.v2"
[providers.openai_compatible]
base_url = "{url}/v1"
credential_url = "{url}/v1"
credential_source = "environment"
[default_model]
provider = "openai_compatible"
model_id = "test"
api_type = "chat_completions"
base_url = "{url}/v1"
""")
    env = {
        k: os.environ[k]
        for k in ("SYSTEMROOT", "TEMP", "TMP", "COMSPEC", "PATHEXT", "PATH")
        if k in os.environ
    }
    env.update(
        HOME=str(work),
        USERPROFILE=str(work),
        LANG="C.UTF-8",
        PYTHONUTF8="1",
        OPENAI_COMPATIBLE_API_KEY="local-test",
        npm_config_registry=url,
        npm_config_cache=str(work / "cache"),
        npm_config_audit="false",
        npm_config_ignore_scripts="true",
        npm_config_fetch_retries="0",
        npm_config_update_notifier="false",
    )

    if WINDOWS:
        env.update(APPDATA=str(work / "Roaming"), LOCALAPPDATA=str(work / "Local"))

    def run(args: list[str], commands: str, *markers: str) -> None:
        result = subprocess.run(
            args, cwd=project, env=env, input=commands.encode(), capture_output=True, timeout=120
        )
        output = result.stdout.decode(errors="replace")
        if result.returncode or any(marker not in output for marker in markers):
            raise RuntimeError(f"{args}: {output}\n{result.stderr.decode(errors='replace')}")

    banner = f"v{version()}"
    run([str(binary)], "/accept\nCheck shell\n/quit\n", banner, "SMOKE_OK")
    (session,) = profile.rglob("session.json")
    run([str(binary)], f"/sessions {session.parent.name}\n/quit\n", banner, "SMOKE_OK")
    prefix = work / "global"
    package = f"luna-core@{version()}"
    npm = shutil.which("npm.cmd" if WINDOWS else "npm")
    npx = shutil.which("npx.cmd" if WINDOWS else "npx")
    if not npm or not npx:
        raise RuntimeError("npm and npx required")
    run([npm, "install", "--global", "--prefix", str(prefix), package], "")
    launcher = prefix / ("luna.cmd" if WINDOWS else "bin/luna")
    run([str(launcher)], "/help\n/quit\n", banner, "/sessions")
    run([npx, "--yes", "--package", package, "luna"], "/help\n/quit\n", banner, "/sessions")


def main(builds: Path) -> None:
    host = target(sys.platform, platform.machine())
    source = builds / f"build-{host}"
    report = json.loads((source / "native/report.json").read_text())
    archive = source / "native" / report["archive"]
    if digest(archive) != report["sha256"]:
        raise ValueError("Wrong standalone checksum")
    SmokeServer.packages = {
        NAME: builds / "build-linux-x64/npm" / f"{NAME}-{version()}.tgz",
        **{
            native_package_name(platform_id): builds
            / f"build-{platform_id}/npm/{native_package_name(platform_id)}-{version()}.tgz"
            for platform_id in TARGETS
        },
    }
    with TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1", 0), SmokeServer) as server:
        work = Path(temp).resolve()
        if WINDOWS:
            with ZipFile(archive) as zipped:
                zipped.extractall(work)
        else:
            with tarfile.open(archive) as tar:
                tar.extractall(work, filter="data")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            binary = work / "luna" / ("luna.exe" if WINDOWS else "luna")
            exercise(work, f"http://127.0.0.1:{server.server_port}", binary)
        finally:
            server.shutdown()


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
