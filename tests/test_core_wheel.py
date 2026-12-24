"""Rebuild Core over a checkout with obsolete server artifacts."""

import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile


def test_wheel_ignores_previous_build(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    for name in ("cli", "core"):
        shutil.copytree(root / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "README.md", "LICENSE", "setup.py"):
        shutil.copy(root / name, tmp_path)

    stale = tmp_path / "build/lib/core/app/server.py"
    stale.parent.mkdir(parents=True)
    stale.touch()
    stale.with_name("__init__.py").touch()
    (stale.parents[1] / "models.py").touch()
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from setuptools import build_meta; build_meta.build_wheel('dist')",
        ],
        cwd=tmp_path,
        check=True,
    )

    (wheel,) = (tmp_path / "dist").glob("*.whl")
    with ZipFile(wheel) as archive:
        files = archive.namelist()
        assert "cli/app.py" in files and "core/agent/session.py" in files
        assert "core/procedures/main_agent.en.md" in files
        assert "core/procedures/init_memory.ru.md" in files
        assert "core/models.py" not in files
        assert not any(name.startswith("core/app/") for name in files)
        (scripts,) = (name for name in files if name.endswith(".dist-info/entry_points.txt"))
        assert b"luna = cli.app:run" in archive.read(scripts)
        assert b"luna-web" not in archive.read(scripts)
        (metadata,) = (name for name in files if name.endswith(".dist-info/METADATA"))
        deps = archive.read(metadata).decode().lower().splitlines()
        assert "core/providers/anthropic.py" in files and "cli/setup/__init__.py" in files
        for package in ("langchain-anthropic", "anthropic", "httpx2"):
            assert any(line.startswith(f"requires-dist: {package}") for line in deps)
        assert not any(
            line.startswith(("requires-dist: qdrant-client", "requires-dist: fastembed"))
            for line in deps
        )
        assert "core/agent/tools/rag_tools.py" not in files
        assert "core/agent/tools/_clients.py" not in files
        assert not any(name.startswith("core/services/") for name in files)
        for language in ("en", "ru"):
            assert b"knowledge_base_" not in archive.read(
                f"core/procedures/main_agent.{language}.md"
            )
