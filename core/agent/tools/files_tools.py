"""
File tools of the flat pool: read, write, edit, ls, find, grep, rm.

They work on ordinary files of the agent's zone without a shell, so the tool itself enforces
zone scoping, the `.runtime/` block and the output limit
(@truncate_output). The zone comes from
the runtime context (get_runtime), so the same tools serve the MainAgent (workspace/) and a
subagent (its own zone + a read-only view of workspace).
"""

from __future__ import annotations

import errno
import re
import stat
from pathlib import Path

from core.agent.runtime import get_runtime
from core.agent.tools import agent_tool
from core.agent.tools.fs_paths import FileAccessError, PathScope
from core.agent.tools.tool_output import cut_window, truncate_output

_NOTHING_FOUND = "(ничего не найдено)"


def _scope() -> PathScope:
    """PathScope of the current agent, built from the runtime context."""
    return PathScope.from_context(get_runtime().context)


def _read_text(p: Path, path: str) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise FileAccessError(f"не текстовый файл или неверная кодировка: {path!r}") from e
    except OSError as e:
        raise FileAccessError(f"не удалось прочитать {path!r}: {e}") from e


def _mode(target: Path, path: str) -> int:
    try:
        return target.stat().st_mode
    except FileNotFoundError as e:
        raise FileAccessError(f"путь не найден: {path!r}") from e
    except NotADirectoryError as e:
        raise FileAccessError(f"компонент пути не каталог: {path!r}") from e
    except OSError as e:
        raise FileAccessError(f"не удалось проверить путь: {path!r}: {e}") from e


def _directory(scope: PathScope, path: str) -> Path:
    target = scope.resolve_read(path)
    mode = _mode(target, path)
    if stat.S_ISREG(mode):
        raise FileAccessError(f"это файл, а не каталог: {path!r}")
    if not stat.S_ISDIR(mode):
        raise FileAccessError(f"не каталог: {path!r}")
    return target


def _rel(f: Path, root: Path) -> str:
    return f.relative_to(root.resolve()).as_posix()


# --- reading (is_write=False) --------------------------------------------------------


@agent_tool(is_write=False)
async def read(path: str, offset: int | None = None, limit: int | None = None) -> str:
    """Read text from a working file or a granted luna:// resource by line number.

    Use read for inspecting file contents, including log tails. Start with read(path).
    A large result reports the displayed range and the total line count N. To inspect
    its last line, call read(path, offset=N, limit=1). To continue from the current
    page, use the next offset printed in the result. Offsets start at 1.
    """
    p = _scope().resolve_read(path)
    if not p.is_file():
        raise FileAccessError(f"файл не найден: {path!r}")
    text = _read_text(p, path)
    lines = text.splitlines(keepends=True)
    total = len(lines)
    windowed = offset is not None or limit is not None

    start = 1 if offset is None else offset
    if windowed:
        if start < 1 or (limit is not None and limit < 1):
            raise FileAccessError("offset и limit должны быть не меньше 1")
        if start > total:
            raise FileAccessError(f"offset {start} за концом файла: в {path!r} строк {total}")
    end = total if limit is None else min(total, start + limit - 1)
    body = "".join(lines[start - 1 : end]) if windowed else text

    cut = cut_window(body, start, total)
    if cut is not None:
        return cut
    return f"[строки {start}–{end} из {total}]\n{body}" if windowed else body


@agent_tool(is_write=False)
@truncate_output("head")
async def ls(path: str = ".") -> str:
    """List the files in a directory (one level). The path is relative (e.g. 'notes/')."""
    scope = _scope()
    _directory(scope, path)
    # Directories first, then files; service directories (.runtime/, spilled output) hidden.
    entries = [child.name + ("/" if child.is_dir() else "") for child in scope.entries(path)]
    return "\n".join(entries) if entries else "(пусто)"


@agent_tool(is_write=False)
@truncate_output("head")
async def find(pattern: str, path: str = ".") -> str:
    """Find files only, never directories. Globs: '*.md' — in the directory, '**/*.md' — in all
    subdirectories, '*report*' — by part of the name. path is the directory to search from;
    paths in the answer are relative to it.
    """
    scope = _scope()
    root = _directory(scope, path)
    try:
        files = sorted(set(scope.files(path, pattern)))
    except (NotImplementedError, ValueError) as e:
        raise FileAccessError(f"неверный шаблон {pattern!r}: {e}") from e
    return "\n".join(_rel(f, root) for f in files) if files else _NOTHING_FOUND


@agent_tool(is_write=False)
@truncate_output("head")
async def grep(
    pattern: str, path: str = ".", glob: str | None = None, ignore_case: bool = False
) -> str:
    """Find lines by content with a regular expression (Python re).

    path is a directory or a single file. glob narrows the set of files (e.g. '*.md'). Each
    match is a 'path:line_number: text' line; the line number works as offset for read.
    """
    try:
        regex = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as e:
        raise FileAccessError(f"неверная регулярка {pattern!r}: {e}") from e

    target = _scope().resolve_read(path)
    if target.is_file():
        root = target.parent
        files = [target.resolve()]
    elif target.is_dir():
        root = target
        files = sorted(set(_scope().files(path, "**/" + (glob or "*"))))
    else:
        raise FileAccessError(f"не найдено: {path!r}")

    hits: list[str] = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # binary or unreadable files are skipped silently
        rel = _rel(f, root)
        for i, line in enumerate(text.splitlines(), 1):
            if regex.search(line):
                hits.append(f"{rel}:{i}: {line}")
    return "\n".join(hits) if hits else _NOTHING_FOUND


# --- writing (is_write=True) ----------------------------------


@agent_tool(is_write=True)
async def write(path: str, content: str) -> str:
    """Create or overwrite a file in the working zone (RW). The path is relative."""
    p = _scope().resolve_write(path)  # the resolver's FileAccessError passes through as is
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    except OSError as e:  # only a real IO failure, with the original
        raise FileAccessError(f"не удалось записать {path!r}: {e}") from e
    return f"Записано: {path} ({len(content)} символов)"


@agent_tool(is_write=True)
async def edit(path: str, old_string: str, new_string: str, replace_all: bool = False) -> str:
    """Replace old_string with new_string in an existing file.

    By default old_string must occur EXACTLY ONCE (otherwise an error — add more context).
    replace_all=True replaces every occurrence.
    """
    p = _scope().resolve_write(path)
    if not p.is_file():
        raise FileAccessError(f"файл не найден: {path!r}")
    text = _read_text(p, path)

    count = text.count(old_string)
    if count == 0:
        raise FileAccessError(f"old_string не найден в {path!r}")
    if count > 1 and not replace_all:
        raise FileAccessError(
            f"old_string встречается {count} раз в {path!r}; уточните контекст или replace_all=True"
        )
    try:
        p.write_text(text.replace(old_string, new_string), encoding="utf-8")
    except OSError as e:
        raise FileAccessError(f"не удалось записать {path!r}: {e}") from e
    return f"Изменён: {path} (замен: {count if replace_all else 1})"


@agent_tool(is_write=True)
async def rm(path: str) -> str:
    """Delete a file or an empty directory in the working zone. Never follow links."""
    target = _scope().resolve_removal(path)
    mode = _mode(target, path)
    try:
        if stat.S_ISDIR(mode):
            target.rmdir()
        elif stat.S_ISREG(mode):
            target.unlink()
        else:
            raise FileAccessError(f"не файл и не каталог: {path!r}")
    except OSError as e:
        if e.errno in (errno.ENOTEMPTY, errno.EEXIST):
            raise FileAccessError(f"каталог не пуст: {path!r}") from e
        raise FileAccessError(f"не удалось удалить {path!r}: {e}") from e
    return f"Удалён: {path}"
