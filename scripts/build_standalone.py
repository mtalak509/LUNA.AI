"""Freeze the Core wheel from HEAD in a fresh native Python 3.11 environment."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = {
    f"core/procedures/{name}.{language}.md"
    for name in (
        "init_memory",
        "main_agent",
        "agents/default-subagent/agent",
        "summary",
        "working_context",
        "attachments",
        "attachments_empty",
    )
    for language in ("en", "ru")
}


def target(system: str, machine: str) -> str:
    if (
        system not in {"linux", "win32"}
        or machine.lower() not in {"amd64", "x86_64"}
        or sys.maxsize <= 2**32
        or sys.version_info[:2] != (3, 11)
    ):
        raise ValueError("Build with native x64 Python 3.11 on Linux or Windows")
    return f"{system}-x64"


def check_member(name: str) -> None:
    parts = name.lower().split("/")
    if (
        parts[0] != "luna"
        or ":" in name
        or "\\" in name
        or any(part.startswith(".env") for part in parts)
        or set(parts)
        & {
            "",
            ".",
            "..",
            ".luna",
            "config.toml",
            "tests",
            "evals",
            "sessions",
            "deepeval",
            "pytest",
            "fastapi",
            "uvicorn",
            "qdrant_client",
            "fastembed",
            "web",
            "docker",
            "rag",
        }
        or re.search(r"/core/(app|services|agent/tools/rag_tools)(/|\.|$)", name.lower())
    ):
        raise ValueError(f"Invalid payload member: {name}")


def wheel_version(path: Path) -> str:
    with ZipFile(path) as wheel:
        names = wheel.namelist()
        for name in names:
            check_member(f"luna/{name}")
        (metadata,) = (n for n in names if n.endswith(".dist-info/METADATA"))
        headers = BytesParser().parsebytes(wheel.read(metadata), headersonly=True)
    version = str(headers["Version"])
    if headers["Name"] != "luna-agent" or not re.fullmatch(r"[0-9][\w.+-]*", version):
        raise ValueError("Expected luna-agent wheel with a valid version")
    return version


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root: Path, windows: bool) -> dict[str, str]:
    exe = root / ("luna.exe" if windows else "luna")
    if not exe.is_file() or exe.is_symlink() or (not windows and not os.access(exe, os.X_OK)):
        raise ValueError("Missing executable")
    files = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root.parent).as_posix()
        check_member(name)
        if path.is_symlink():
            link = path.readlink()
            if (
                windows
                or link.is_absolute()
                or not path.is_file()
                or not path.resolve().is_relative_to(root.resolve())
            ):
                raise ValueError(f"Invalid link: {name}")
            depth = len(path.relative_to(root).parts) - 1
            for part in link.parts:
                depth += -1 if part == ".." else 1
                if depth < 0:
                    raise ValueError(f"Escaping link: {name}")
            files[name] = f"link:{link}"
        elif path.is_file():
            files[name] = digest(path)
        elif not path.is_dir():
            raise ValueError(f"Invalid file: {name}")
    return files


def strip_owner(member: tarfile.TarInfo) -> tarfile.TarInfo:
    member.uid = member.gid = 0
    member.uname = member.gname = ""
    return member


def package(root: Path, output: Path, host: str, version: str) -> Path:
    windows = host == "win32-x64"
    files = inventory(root, windows)
    output.mkdir(parents=True)
    archive = output / (f"luna-{version}-{host}" + (".zip" if windows else ".tar.gz"))
    with TemporaryDirectory(dir=output) as temp:
        if windows:
            with ZipFile(archive, "x", compression=ZIP_DEFLATED) as bundle:
                for name in files:
                    bundle.write(root.parent / name, name)
            with ZipFile(archive) as bundle:
                bundle.extractall(temp)
        else:
            with tarfile.open(archive, "x:gz", compresslevel=6) as tar:
                for name in files:
                    tar.add(root.parent / name, name, recursive=False, filter=strip_owner)
            with tarfile.open(archive) as tar:
                tar.extractall(temp, filter="data")
        moved = Path(temp, "luna").rename(output / "luna")
    if inventory(moved, windows) != files:
        raise ValueError("Extracted files differ from the frozen distribution")
    return archive


def check_modules(listing: str) -> None:
    for line in listing.splitlines():
        if not line.startswith(" "):
            continue
        # Third-party APIs such as requests.sessions are unrelated to LUNA user data.
        name = line.strip()
        package = name.partition(".")[0]
        if package in {"core", "cli"}:
            check_member("luna/" + name.replace(".", "/"))
        else:
            check_member("luna/" + package)


def freeze_args() -> list[str]:
    args = [
        "--console",
        "--onedir",
        "--noupx",
        "--python-option",
        "X utf8",
        "--name",
        "luna",
        "--collect-data",
        "core",
        "--collect-data",
        "certifi",
        "--collect-submodules",
        "tiktoken_ext",
    ]
    if sys.platform == "win32":
        # pywin32 imports this dynamically when converting file timestamps.
        args.extend(["--hidden-import", "win32timezone"])
    for package_name in (
        "langchain_core",
        "langchain_openai",
        "langchain_anthropic",
        "anthropic",
        "httpx2",
        "langgraph",
    ):
        args.extend(["--collect-submodules", package_name, "--collect-data", package_name])
    for dist in (
        "luna-agent",
        "langchain",
        "langchain-core",
        "langgraph",
        "langchain-openai",
        "langchain-anthropic",
        "anthropic",
        "httpx2",
    ):
        args.extend(["--copy-metadata", dist])
    for excluded in ("pytest", "test", "setuptools", "wheel"):
        args.extend(["--exclude-module", excluded])
    return args


def freeze(work: Path, python: Path, wheel: Path) -> str:
    shutil.copy(work / "src/scripts/frozen_entry.py", work)
    subprocess.run(
        [python, "-I", "-m", "PyInstaller", *freeze_args(), "frozen_entry.py"], cwd=work, check=True
    )

    payload = work / "dist/luna"
    support = payload / "_internal"
    for info in support.glob("*.dist-info"):
        for name in ("direct_url.json", "uv_cache.json"):
            (info / name).unlink(missing_ok=True)
    with ZipFile(wheel) as source:
        prompts = {
            name: source.read(name)
            for name in source.namelist()
            if name.startswith("core/procedures/")
        }
        frozen = {
            path.relative_to(support).as_posix(): path.read_bytes()
            for path in (support / "core/procedures").rglob("*")
            if path.is_file()
        }
        if not PROMPTS <= prompts.keys() or prompts != frozen:
            raise ValueError("Missing or modified procedures")
    if not (support / "certifi/cacert.pem").is_file():
        raise ValueError("Missing certificate bundle")

    exe = payload / ("luna.exe" if os.name == "nt" else "luna")
    modules = subprocess.check_output(
        [python, "-I", "-m", "PyInstaller.utils.cliutils.archive_viewer", "-r", "-b", exe],
        cwd=work,
        text=True,
    )
    check_modules(modules)
    return modules


def smoke_test(directory: Path, work: Path, version: str) -> None:
    home = work / "дом пользователя"
    cwd = work / "новый проект"
    home.mkdir()
    cwd.mkdir()
    (cwd / "pyproject.toml").write_text('[project]\nversion = "9.9.9"\n')
    (cwd / ".env").write_text("OPENROUTER_API_KEY=project-sentinel\n")
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "TEMP", "TMP") if k in os.environ}
    env.update(HOME=str(home), USERPROFILE=str(home), PATH="", LANG="C.UTF-8")
    exe = directory / ("luna.exe" if os.name == "nt" else "luna")
    for commands in (b"/help\n/quit\n", b"/quit\n"):
        result = subprocess.run(
            [exe], cwd=cwd, env=env, input=commands, capture_output=True, timeout=60
        )
        if (
            result.returncode
            or f"v{version}\n".encode() not in result.stdout.replace(b"\r", b"")
            or b"project-sentinel" in result.stdout + result.stderr
            or (
                commands.startswith(b"/help")
                and any(cmd not in result.stdout for cmd in (b"/sessions", b"/setup"))
            )
        ):
            raise RuntimeError(f"Standalone startup failed: {result.stdout!r} {result.stderr!r}")


def main() -> None:
    host = target(sys.platform, platform.machine())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / host)
    output = parser.parse_args().output.resolve()
    if output.exists():
        parser.error(f"Choose a new output directory: {output}")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with TemporaryDirectory(prefix="luna-") as staging:
        work = Path(staging)
        source = work / "src"
        subprocess.run(
            [
                "git",
                "archive",
                "--format=zip",
                "-o",
                work / "src.zip",
                revision,
                "core",
                "cli",
                "pyproject.toml",
                "setup.py",
                "LICENSE",
                "README.md",
                "scripts/frozen_entry.py",
                "scripts/requirements-build.txt",
                "scripts/constraints-release.txt",
            ],
            cwd=ROOT,
            check=True,
        )
        with ZipFile(work / "src.zip") as snapshot:
            snapshot.extractall(source)
        python = work / ("env/Scripts/python.exe" if os.name == "nt" else "env/bin/python")
        subprocess.run(["uv", "venv", "--python", sys.executable, "env"], cwd=work, check=True)
        install = ["uv", "pip", "install", "--python", str(python)]
        subprocess.run([*install, "-r", "src/scripts/requirements-build.txt"], cwd=work, check=True)
        subprocess.run(
            ["uv", "build", "--wheel", "--no-build-isolation", "--python", python],
            cwd=source,
            check=True,
        )
        (wheel,) = (source / "dist").glob("*.whl")
        version = wheel_version(wheel)
        subprocess.run(
            [*install, "-c", "src/scripts/constraints-release.txt", wheel], cwd=work, check=True
        )
        modules = freeze(work, python, wheel)
        archive = package(work / "dist/luna", output, host, version)
        smoke_test(output / "luna", work, version)
        shutil.copy(wheel, output)
        (output / "modules.txt").write_text(modules, encoding="utf-8")
        report = {
            "commit": revision,
            "host": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "command": sys.argv,
            "uv": subprocess.check_output(["uv", "--version"], text=True).strip(),
            "packages": json.loads(
                subprocess.check_output(
                    ["uv", "pip", "list", "--python", python, "--format=json"], cwd=work
                )
            ),
            "archive": archive.name,
            "sha256": digest(archive),
            "compressed_bytes": archive.stat().st_size,
            "extracted_bytes": sum(
                p.stat().st_size
                for p in (output / "luna").rglob("*")
                if p.is_file() and not p.is_symlink()
            ),
        }
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(archive, report["sha256"])


if __name__ == "__main__":
    main()
