"""Standard-library-only process gate for installed and frozen Windows shells."""

import base64
import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

POWERSHELL_FLAGS = [
    "-NoLogo",
    "-NoProfile",
    "-NonInteractive",
    "-OutputFormat",
    "Text",
    "-EncodedCommand",
]


def _reset_dll_directory() -> None:
    # Only the helper resets PyInstaller's DLL path. The main process still needs it.
    windows: Any = ctypes
    if not windows.windll.kernel32.SetDllDirectoryW(None):
        raise windows.WinError()


def _native_environment() -> dict[str, str]:
    _reset_dll_directory()
    root = Path(sys._MEIPASS).resolve()  # type: ignore[attr-defined]
    env = os.environ.copy()
    if "PATH" in env:
        env["PATH"] = os.pathsep.join(
            part
            for part in env["PATH"].split(os.pathsep)
            if not Path(part.strip('"')).resolve().is_relative_to(root)
        )
    return env


def _signal(message: bytes) -> None:
    sys.stderr.buffer.write(message + b"\n")
    sys.stderr.buffer.flush()


def _run(argv: list[str], *, frozen: bool) -> int:
    _signal(b"READY")
    if sys.stdin.buffer.read(1) != b"\x01":
        return 125
    try:
        child = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            env=_native_environment() if frozen else None,
        )
    except (OSError, ValueError) as exc:
        message = str(exc).replace("\n", " ").replace("\r", " ")
        _signal(b"ERROR " + message.encode("utf-8")[:2048])
        return 125
    _signal(b"OK")
    return child.wait()


def run_frozen_helper(args: list[str]) -> int:
    if len(args) != 1:
        return 125
    try:
        argv = json.loads(args[0])
    except ValueError:
        return 125
    if (
        not isinstance(argv, list)
        or len(argv) != len(POWERSHELL_FLAGS) + 2
        or not all(isinstance(arg, str) and arg for arg in argv)
        or Path(argv[0]).name.lower() not in {"powershell.exe", "pwsh.exe"}
        or argv[1:-1] != POWERSHELL_FLAGS
    ):
        return 125
    try:
        base64.b64decode(argv[-1], validate=True).decode("utf-16-le")
    except ValueError:
        return 125
    return _run(argv, frozen=True)


if __name__ == "__main__":
    raise SystemExit(_run(json.loads(sys.argv[1]), frozen=False))
