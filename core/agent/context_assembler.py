"""Assemble immutable main-agent instructions and bounded workspace memory."""

import codecs
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from core.agent.procedures import MAIN_PROMPT_REL, load_agent_prompt
from core.agent.tools.fs_paths import FileAccessError, PathScope

_WARN_BYTES = 8192
_MAX_BYTES = 32768


@dataclass(frozen=True)
class ContextBlock:
    name: str
    content: str
    truncated: bool = False


@dataclass(frozen=True)
class AgentContext:
    system_prompt: str
    memory: tuple[ContextBlock, ...] = ()


class ContextAssembler:
    _sources = ("LUNA.md",)

    def __init__(self, procedures_root: Path, scope: PathScope) -> None:
        self._procedures_root = procedures_root
        self._scope = scope
        self._warnings: list[str] = []

    @property
    def warnings(self) -> tuple[str, ...]:
        return tuple(self._warnings)

    def _read(self, name: str, remaining: int) -> tuple[bytes, bool]:
        path = self._scope.resolve_read(name)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise OSError("Expected a regular file")
        if remaining == 0:
            return b"", info.st_size > 0
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags)
        try:
            opened = os.fstat(fd)
            if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(info, opened):
                raise OSError("Project memory source changed before opening")
            data = bytearray()
            while len(data) <= remaining:
                chunk = os.read(fd, remaining + 1 - len(data))
                if not chunk:
                    break
                data.extend(chunk)
        finally:
            os.close(fd)
        return bytes(data[:remaining]), len(data) > remaining

    def assemble(self) -> AgentContext:
        self._warnings.clear()
        prompt = load_agent_prompt(self._procedures_root, MAIN_PROMPT_REL)
        memory: list[ContextBlock] = []
        remaining = _MAX_BYTES
        size_notice = ""
        truncated_names: list[str] = []
        for name in self._sources:
            try:
                prefix, truncated = self._read(name, remaining)
            except FileNotFoundError:
                continue
            except (OSError, FileAccessError):
                self._warnings.append(f"{name}: could not read project memory.")
                continue

            remaining -= len(prefix)
            try:
                text = codecs.getincrementaldecoder("utf-8")().decode(prefix, final=not truncated)
            except UnicodeDecodeError:
                self._warnings.append(f"{name}: invalid UTF-8 in project memory.")
                continue
            if not text.strip():
                if not truncated:
                    continue
                text = ""
            memory.append(ContextBlock(name, text, truncated))
            if truncated:
                truncated_names.append(name)
            elif not size_notice and _MAX_BYTES - remaining > _WARN_BYTES:
                loaded = _MAX_BYTES - remaining
                size_notice = (
                    f"{name}: loaded {loaded} of {_MAX_BYTES} bytes. "
                    f"Warning threshold: {_WARN_BYTES}."
                )

        if truncated_names:
            names = ", ".join(truncated_names)
            self._warnings.append(
                f"{names}: project memory truncated at {_MAX_BYTES // 1024} KiB "
                f"({_MAX_BYTES} bytes). Later instructions may be missing."
            )
        elif size_notice:
            self._warnings.append(size_notice)
        return AgentContext(prompt, tuple(memory))
