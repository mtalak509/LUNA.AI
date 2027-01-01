"""
Unit tests for the file tools: read, write, edit, ls, find, grep, rm.

Tests exercise the file tools through their normal asynchronous invocation.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.agent.tools import files_tools as ft
from core.agent.tools import tool_output as to
from core.agent.tools.fs_paths import SPILL_DIR, FileAccessError


@pytest.fixture()
def env(tmp_path: Path) -> tuple[Path, Path]:
    """(workspace, subagent_zone). Zones are filled with notes/ + .runtime/."""
    workspace = tmp_path / "session" / "workspace"
    subagent = tmp_path / "session" / "subagents" / "uid"
    (workspace / "notes").mkdir(parents=True)
    (workspace / ".runtime").mkdir()
    (subagent / "notes").mkdir(parents=True)
    (subagent / ".runtime").mkdir()
    return workspace, subagent


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    *,
    workspace: Path,
    agent_scope: str = "main",
    subagent: Path | None = None,
) -> None:
    ctx = SimpleNamespace(
        agent_scope=agent_scope,
        workspace_path=workspace,
        session_root=workspace.parent,
        subagent_path=subagent,
    )
    rt = SimpleNamespace(context=ctx)
    monkeypatch.setattr(ft, "get_runtime", lambda *a, **k: rt)
    monkeypatch.setattr(to, "get_runtime", lambda *a, **k: rt)


async def test_write_then_read_roundtrip(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)

    await ft.write.ainvoke({"path": "notes/a.md", "content": "hello"})
    assert (workspace / "notes" / "a.md").read_text(encoding="utf-8") == "hello"
    assert await ft.read.ainvoke({"path": "notes/a.md"}) == "hello"


async def test_write_creates_no_snapshot(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    await ft.write.ainvoke({"path": "x.md", "content": "v"})
    assert not (workspace.parent / "checkpoints").exists()


async def test_read_missing_raises(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    with pytest.raises(FileAccessError):
        await ft.read.ainvoke({"path": "nope.md"})


# --- скоуп / .runtime / traversal ----------------------------------------------------


async def test_write_to_runtime_blocked_and_no_checkpoint(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    with pytest.raises(FileAccessError):
        await ft.write.ainvoke({"path": ".runtime/hack.jsonl", "content": "x"})
    # отказ резолвера до тела → снимка нет (failed tool call чекпоинт не создаёт)
    assert not (workspace.parent / "checkpoints").exists()


async def test_write_traversal_blocked(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    with pytest.raises(FileAccessError):
        await ft.write.ainvoke({"path": "../escape.md", "content": "x"})


# --- ls ------------------------------------------------------------------------------


async def test_list_hides_runtime_and_sorts(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    (workspace / "z.md").write_text("z", encoding="utf-8")
    out = await ft.ls.ainvoke({"path": "."})
    lines = out.splitlines()
    assert ".runtime" not in out  # runtime-каталог скрыт
    assert lines == ["notes/", "z.md"]  # каталоги раньше файлов


async def test_list_empty_dir(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    assert await ft.ls.ainvoke({"path": "notes"}) == "(пусто)"


# --- read window ---------------------------------------------------------------------


def _big(workspace: Path) -> None:
    (workspace / "notes" / "big.md").write_text(
        "".join(f"line{i}\n" for i in range(1, 11)), encoding="utf-8"
    )


async def test_read_whole_file_without_window(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _big(workspace)
    out = await ft.read.ainvoke({"path": "notes/big.md"})
    assert out == "".join(f"line{i}\n" for i in range(1, 11))


async def test_read_window_middle(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _big(workspace)
    out = await ft.read.ainvoke({"path": "notes/big.md", "offset": 4, "limit": 3})
    assert out == "[строки 4–6 из 10]\nline4\nline5\nline6\n"


async def test_read_window_to_end(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _big(workspace)
    out = await ft.read.ainvoke({"path": "notes/big.md", "offset": 9})
    assert out == "[строки 9–10 из 10]\nline9\nline10\n"


async def test_read_limit_only_starts_at_first_line(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _big(workspace)
    out = await ft.read.ainvoke({"path": "notes/big.md", "limit": 2})
    assert out == "[строки 1–2 из 10]\nline1\nline2\n"


async def test_read_limit_past_end_clamped(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _big(workspace)
    out = await ft.read.ainvoke({"path": "notes/big.md", "offset": 9, "limit": 50})
    assert out.startswith("[строки 9–10 из 10]\n")


async def test_read_offset_past_end_raises(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _big(workspace)
    with pytest.raises(FileAccessError, match="10"):
        await ft.read.ainvoke({"path": "notes/big.md", "offset": 11})


@pytest.mark.parametrize("window", [{"offset": 0}, {"limit": 0}, {"offset": -1, "limit": 2}])
async def test_read_invalid_window_raises(env, monkeypatch, window) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _big(workspace)
    with pytest.raises(FileAccessError):
        await ft.read.ainvoke({"path": "notes/big.md", **window})


async def test_read_window_normalizes_crlf_and_keeps_last_line(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    (workspace / "crlf.md").write_bytes(b"a\r\nb\r\nc")
    out = await ft.read.ainvoke({"path": "crlf.md", "offset": 2})
    assert out == "[строки 2–3 из 3]\nb\nc"  # the same newlines edit sees


# --- find ----------------------------------------------------------------------------


def _tree(workspace: Path) -> None:
    (workspace / "notes" / "sub").mkdir()
    (workspace / "notes" / "a.md").write_text("a", encoding="utf-8")
    (workspace / "notes" / "b.txt").write_text("b", encoding="utf-8")
    (workspace / "notes" / "sub" / "c.md").write_text("c", encoding="utf-8")
    (workspace / ".runtime" / "x.md").write_text("x", encoding="utf-8")


async def test_find_glob_one_level(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _tree(workspace)
    assert await ft.find.ainvoke({"pattern": "*.md", "path": "notes"}) == "a.md"


async def test_find_glob_recursive(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _tree(workspace)
    assert await ft.find.ainvoke({"pattern": "**/*.md"}) == "notes/a.md\nnotes/sub/c.md"


async def test_find_substring_pattern(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _tree(workspace)
    assert await ft.find.ainvoke({"pattern": "*b*", "path": "notes"}) == "b.txt"


async def test_find_returns_files_only(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _tree(workspace)
    assert await ft.find.ainvoke({"pattern": "*", "path": "notes"}) == "a.md\nb.txt"


async def test_find_nothing(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _tree(workspace)
    assert await ft.find.ainvoke({"pattern": "*.pdf"}) == "(ничего не найдено)"


async def test_find_escaping_pattern_stays_in_zone(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _tree(workspace)
    (workspace.parent / "outside.md").write_text("o", encoding="utf-8")
    assert await ft.find.ainvoke({"pattern": "../*"}) == "(ничего не найдено)"
    with pytest.raises(FileAccessError):
        await ft.find.ainvoke({"pattern": "/etc/*"})


async def test_subagent_find_in_workspace_view(env, monkeypatch) -> None:
    workspace, subagent = env
    _patch(
        monkeypatch,
        workspace=workspace,
        agent_scope="subagent",
        subagent=subagent,
    )
    _tree(workspace)
    assert await ft.find.ainvoke({"pattern": "*.md", "path": "luna://workspace/notes"}) == "a.md"


# --- grep ----------------------------------------------------------------------------


def _grep_tree(workspace: Path) -> None:
    (workspace / "notes" / "a.md").write_text("Alpha\nbeta\nalpha beta\n", encoding="utf-8")
    (workspace / "notes" / "b.txt").write_text("alpha\n", encoding="utf-8")
    (workspace / "notes" / "bin.dat").write_bytes(b"\xff\xfe\x00alpha")
    (workspace / ".runtime" / "x.md").write_text("alpha\n", encoding="utf-8")


async def test_grep_all_matches_in_file(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    out = await ft.grep.ainvoke({"pattern": "beta", "glob": "*.md"})
    assert out == "notes/a.md:2: beta\nnotes/a.md:3: alpha beta"


async def test_grep_ignore_case(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    out = await ft.grep.ainvoke({"pattern": "alpha", "glob": "*.md", "ignore_case": True})
    assert out == "notes/a.md:1: Alpha\nnotes/a.md:3: alpha beta"


async def test_grep_regex(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    assert await ft.grep.ainvoke({"pattern": "^beta$"}) == "notes/a.md:2: beta"


async def test_grep_glob_filter(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    assert await ft.grep.ainvoke({"pattern": "alpha", "glob": "*.txt"}) == "notes/b.txt:1: alpha"


async def test_grep_single_file_path(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    out = await ft.grep.ainvoke({"pattern": "beta", "path": "notes/a.md"})
    assert out == "a.md:2: beta\na.md:3: alpha beta"


async def test_grep_invalid_regex_raises(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    with pytest.raises(FileAccessError, match=r"missing \)"):
        await ft.grep.ainvoke({"pattern": "("})


async def test_grep_skips_binary_and_runtime(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    out = await ft.grep.ainvoke({"pattern": "alpha"})
    assert out == "notes/a.md:3: alpha beta\nnotes/b.txt:1: alpha"


async def test_grep_nothing(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    assert await ft.grep.ainvoke({"pattern": "gamma"}) == "(ничего не найдено)"


async def test_grep_files_only_counts_unique_paths(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    (workspace / "notes/c.md").write_text("alpha", encoding="utf-8")
    args = dict(pattern="alpha", ignore_case=True, files_only=True, max_results=2)
    assert await ft.grep.ainvoke(args) == "notes/a.md\nnotes/b.txt"
    assert await ft.grep.ainvoke({**args, "glob": "*.md"}) == "notes/a.md\nnotes/c.md"
    assert await ft.grep.ainvoke({**args, "path": "notes/a.md"}) == "a.md"


async def test_grep_context_merges_overlaps_and_clips_edges(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    out = await ft.grep.ainvoke({"pattern": "alpha", "ignore_case": True, "context": 2})
    assert out.splitlines() == [
        "notes/a.md:1: Alpha",
        "notes/a.md-2- beta",
        "notes/a.md:3: alpha beta",
        "notes/b.txt:1: alpha",
    ]


async def test_grep_adjacent_hit_after_limit_is_context_only(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    result = await ft.grep.ainvoke(
        {"pattern": "beta", "path": "notes/a.md", "context": 1, "max_results": 1}
    )
    assert result.splitlines() == ["a.md-1- Alpha", "a.md:2: beta", "a.md-3- alpha beta"]


async def test_grep_limit_counts_matching_lines_across_files(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _grep_tree(workspace)
    (workspace / "notes/b.txt").write_text("before\nalpha\nafter\nalpha", encoding="utf-8")
    args = dict(pattern="alpha", context=1, max_results=2)
    assert (await ft.grep.ainvoke(args)).splitlines() == [
        "notes/a.md-2- beta",
        "notes/a.md:3: alpha beta",
        "notes/b.txt-1- before",
        "notes/b.txt:2: alpha",
        "notes/b.txt-3- after",
    ]
    assert await ft.grep.ainvoke({**args, "pattern": "absent"}) == "(ничего не найдено)"


@pytest.mark.parametrize(
    "options",
    [{"context": -1}, {"max_results": 0}, {"max_results": -1}, {"files_only": True, "context": 1}],
)
async def test_grep_rejects_invalid_options(env, monkeypatch, options) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    with pytest.raises(FileAccessError, match="context|max_results"):
        await ft.grep.ainvoke({"pattern": "x", **options})


async def test_ls_details_are_opt_in_and_scoped(env, monkeypatch) -> None:
    workspace, subagent = env
    _patch(monkeypatch, workspace=workspace, agent_scope="subagent", subagent=subagent)
    note = workspace / "two words.md"
    note.write_bytes("я".encode())
    for entry in (note, workspace / "notes"):
        os.utime(entry, (1704067200, 1704067200))
    args = {"path": "luna://workspace/"}
    assert await ft.ls.ainvoke(args) == "notes/\ntwo words.md"
    out = await ft.ls.ainvoke({**args, "details": True})
    assert out.splitlines() == [
        "notes/\t-\t2024-01-01T00:00:00Z",
        "two words.md\t2\t2024-01-01T00:00:00Z",
    ]


# --- edit ----------------------------------------------------------------------------


async def test_edit_single_replace(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    (workspace / "c.md").write_text("foo bar baz", encoding="utf-8")
    await ft.edit.ainvoke({"path": "c.md", "old_string": "bar", "new_string": "QUX"})
    assert (workspace / "c.md").read_text(encoding="utf-8") == "foo QUX baz"


async def test_edit_ambiguous_raises_and_no_write(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    (workspace / "d.md").write_text("x x x", encoding="utf-8")
    with pytest.raises(FileAccessError):
        await ft.edit.ainvoke({"path": "d.md", "old_string": "x", "new_string": "Y"})
    assert (workspace / "d.md").read_text(encoding="utf-8") == "x x x"  # файл не тронут
    assert not (workspace.parent / "checkpoints").exists()  # ошибка до записи → снимка нет


async def test_edit_replace_all(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    (workspace / "e.md").write_text("x x x", encoding="utf-8")
    await ft.edit.ainvoke(
        {"path": "e.md", "old_string": "x", "new_string": "Y", "replace_all": True}
    )
    assert (workspace / "e.md").read_text(encoding="utf-8") == "Y Y Y"


async def test_edit_missing_file_raises(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    with pytest.raises(FileAccessError):
        await ft.edit.ainvoke({"path": "ghost.md", "old_string": "a", "new_string": "b"})


# --- rm ------------------------------------------------------------------------------


@pytest.mark.parametrize("tool", [ft.ls, ft.find], ids=["ls", "find"])
@pytest.mark.parametrize(
    ("path", "message"), [("missing", "путь не найден"), ("note.md", "файл, а не каталог")]
)
async def test_directory_error_identifies_cause(env, monkeypatch, tool, path, message) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    (workspace / "note.md").touch()
    args = {"path": path}
    if tool is ft.find:
        args["pattern"] = "*"
    with pytest.raises(FileAccessError, match=message) as error:
        await tool.ainvoke(args)
    assert path in str(error.value)


def test_find_describes_file_only_results() -> None:
    assert "files only" in ft.find.description.lower()


async def test_delete_empty_directory_in_own_zone(env, monkeypatch) -> None:
    workspace, subagent = env
    _patch(monkeypatch, workspace=workspace, agent_scope="subagent", subagent=subagent)
    await ft.rm.ainvoke({"path": "notes/"})
    assert not (subagent / "notes").exists()
    assert (workspace / "notes").is_dir()
    with pytest.raises(FileAccessError):
        await ft.rm.ainvoke({"path": "luna://workspace/notes"})
    _patch(monkeypatch, workspace=workspace)
    await ft.rm.ainvoke({"path": "./notes"})
    assert not (workspace / "notes").exists()


async def test_delete_nonempty_directory_preserves_hidden_contents(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    hidden = workspace / "notes" / ".runtime"
    hidden.mkdir()
    with pytest.raises(FileAccessError, match="каталог не пуст"):
        await ft.rm.ainvoke({"path": "notes"})
    assert hidden.is_dir()


@pytest.mark.parametrize("agent_scope", ["main", "subagent"])
async def test_delete_refuses_empty_zone_root(env, monkeypatch, agent_scope) -> None:
    workspace, subagent = env
    own = subagent if agent_scope == "subagent" else None
    zone = own or workspace
    _patch(monkeypatch, workspace=workspace, agent_scope=agent_scope, subagent=own)
    (zone / ".runtime").rmdir()
    (zone / "notes").rmdir()
    with pytest.raises(FileAccessError):
        await ft.rm.ainvoke({"path": "./."})
    assert zone.is_dir()


@pytest.mark.parametrize("path", ["link", "link/child", "link/file.md"])
async def test_delete_does_not_follow_links(env, monkeypatch, path) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    target = workspace / "notes"
    if path == "link/child":
        (target / "child").mkdir()
    elif path == "link/file.md":
        (target / "file.md").touch()
    link = workspace / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks unavailable")
    with pytest.raises(FileAccessError):
        await ft.rm.ainvoke({"path": path})
    assert link.is_symlink()
    assert (workspace / path).exists()


async def test_delete_file(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    (workspace / "g.md").write_text("g", encoding="utf-8")
    await ft.rm.ainvoke({"path": "g.md"})
    assert not (workspace / "g.md").exists()
    assert not (workspace.parent / "checkpoints").exists()


async def test_delete_missing_raises(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    with pytest.raises(FileAccessError, match="путь не найден"):
        await ft.rm.ainvoke({"path": "ghost.md"})


# --- субагентский скоуп --------------------------------------------------------------


async def test_subagent_writes_to_own_zone(env, monkeypatch) -> None:
    workspace, subagent = env
    _patch(
        monkeypatch,
        workspace=workspace,
        agent_scope="subagent",
        subagent=subagent,
    )
    await ft.write.ainvoke({"path": "notes/working.md", "content": "sub"})
    assert (subagent / "notes" / "working.md").read_text(encoding="utf-8") == "sub"
    assert not (workspace / "notes" / "working.md").exists()  # в workspace не попало


async def test_subagent_cannot_write_workspace(env, monkeypatch) -> None:
    workspace, subagent = env
    _patch(
        monkeypatch,
        workspace=workspace,
        agent_scope="subagent",
        subagent=subagent,
    )
    with pytest.raises(FileAccessError):
        await ft.write.ainvoke({"path": "luna://workspace/notes/x.md", "content": "x"})


async def test_subagent_reads_workspace_readonly(env, monkeypatch) -> None:
    workspace, subagent = env
    _patch(
        monkeypatch,
        workspace=workspace,
        agent_scope="subagent",
        subagent=subagent,
    )
    (workspace / "notes" / "decisions.md").write_text("RO", encoding="utf-8")
    out = await ft.read.ainvoke({"path": "luna://workspace/notes/decisions.md"})
    assert out == "RO"


# --- truncation of large output ------------------------------------------------------


def _big_log(workspace: Path, lines: int = 3000) -> Path:
    log = workspace / "app.log"
    log.write_text("".join(f"{i} ERROR boom\n" for i in range(1, lines + 1)), encoding="utf-8")
    return log


async def test_grep_large_output_is_cut_and_spilled(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _big_log(workspace)

    out = await ft.grep.ainvoke({"pattern": "ERROR", "path": "app.log"})
    assert out.splitlines()[0] == "app.log:1: 1 ERROR boom"
    # grep lines are long enough that the 50 KB limit bites before the line limit.
    assert "из 3000 строк, 50 КБ из" in out.splitlines()[-1]
    spills = list((workspace.parent / SPILL_DIR / "main").iterdir())
    assert len(spills) == 1 and spills[0].name.startswith("grep-")


async def test_read_large_file_is_cut_without_spill(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _big_log(workspace)

    out = await ft.read.ainvoke({"path": "app.log"})
    assert "offset=2001" in out.splitlines()[-1]
    assert not (workspace.parent / SPILL_DIR / "main").exists()


async def test_read_window_cut_does_not_lose_a_line(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    _big_log(workspace)

    out = await ft.read.ainvoke({"path": "app.log", "offset": 1, "limit": 3000})
    lines = out.splitlines()
    assert lines[0] == "[строки 1–2000 из 3000]"
    assert lines[-2] == "2000 ERROR boom"
    assert lines[-1].endswith("Продолжай с offset=2001.]")


async def test_spill_is_readable_but_hidden_from_ls_find_grep(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    (workspace.parent / SPILL_DIR / "main").mkdir(parents=True)
    (workspace.parent / SPILL_DIR / "main" / "grep-1.txt").write_text("needle", encoding="utf-8")

    assert await ft.read.ainvoke({"path": "luna://outputs/grep-1.txt"}) == "needle"
    assert SPILL_DIR not in await ft.ls.ainvoke({"path": "."})
    assert await ft.find.ainvoke({"pattern": "**/*.txt"}) == "(ничего не найдено)"
    assert await ft.grep.ainvoke({"pattern": "needle"}) == "(ничего не найдено)"


async def test_spill_cannot_be_written_edited_or_removed(env, monkeypatch) -> None:
    workspace, _ = env
    _patch(monkeypatch, workspace=workspace)
    (workspace.parent / SPILL_DIR / "main").mkdir(parents=True)
    spill = workspace.parent / SPILL_DIR / "main" / "grep-1.txt"
    spill.write_text("needle", encoding="utf-8")

    calls = [
        (ft.write, {"path": "luna://outputs/summary.md", "content": "x"}),
        (ft.edit, {"path": "luna://outputs/grep-1.txt", "old_string": "needle", "new_string": "y"}),
        (ft.rm, {"path": "luna://outputs/grep-1.txt"}),
    ]
    for tool, args in calls:
        with pytest.raises(FileAccessError, match="Read-only"):
            await tool.ainvoke(args)
    assert spill.read_text(encoding="utf-8") == "needle"
    assert not (workspace.parent / SPILL_DIR / "main" / "summary.md").exists()
