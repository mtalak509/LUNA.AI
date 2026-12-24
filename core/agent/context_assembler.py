"""Assemble immutable main-agent instructions and bounded workspace memory."""

import codecs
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
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            raise OSError("Expected a regular file")
        if remaining == 0:
            return b"", info.st_size > 0
        with path.open("rb") as stream:
            data = stream.read(remaining + 1)
        return data[:remaining], len(data) > remaining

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
            if not truncated and not text.strip():
                continue
            memory.append(ContextBlock(name, text, truncated))
            if truncated:
                truncated_names.append(name)
            elif not size_notice and _MAX_BYTES - remaining > _WARN_BYTES:
                size_notice = f"{name}: project memory exceeds {_WARN_BYTES} bytes."

        if truncated_names:
            names = ", ".join(truncated_names)
            self._warnings.append(f"{names}: project memory truncated at {_MAX_BYTES} bytes.")
        elif size_notice:
            self._warnings.append(size_notice)
        return AgentContext(prompt, tuple(memory))
