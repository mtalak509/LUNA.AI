import os
from pathlib import Path

import pytest

from core.agent.context_assembler import AgentContext, ContextAssembler, ContextBlock
from core.agent.tools.fs_paths import PathScope


@pytest.fixture
def project(tmp_path: Path, request: pytest.FixtureRequest) -> tuple[ContextAssembler, Path]:
    session = tmp_path / "session"
    workspace = (
        session / "workspace"
        if getattr(request, "param", "") == "managed"
        else tmp_path / "external"
    )
    workspace.mkdir(parents=True)
    procedures = tmp_path / "procedures"
    procedures.mkdir()
    (procedures / "main_agent.en.md").write_text("---\nname: bundled\n---\nmain", encoding="utf-8")
    scope = PathScope(agent_scope="main", workspace_path=workspace, session_root=session)
    return ContextAssembler(procedures, scope), workspace


@pytest.mark.parametrize("project", ["managed", "external"], indirect=True)
def test_preserves_project_frontmatter(project):
    assembler, root = project
    data = b"---\r\na: b\r\n---\r\nBody \r\n"
    (root / "LUNA.md").write_bytes(data)
    assert assembler.assemble() == AgentContext("main", (ContextBlock("LUNA.md", data.decode()),))
    assert assembler.warnings == ()
    assert (root / "LUNA.md").read_bytes() == data


@pytest.mark.parametrize(
    "size,notice,partial",
    [
        (8191, False, False),
        (8192, False, False),
        (8193, True, False),
        (32767, True, False),
        (32768, True, False),
        (32769, True, True),
    ],
)
def test_size_boundaries(project, size, notice, partial):
    assembler, root = project
    data = b"a" * size
    (root / "LUNA.md").write_bytes(data)
    assert assembler.assemble().memory == (
        ContextBlock("LUNA.md", "a" * min(size, 32768), partial),
    )
    assert len(assembler.warnings) == int(notice)
    if notice and partial:
        assert "LUNA.md" in assembler.warnings[0]
        assert "32768" in assembler.warnings[0]
    elif notice:
        assert assembler.warnings == (
            f"LUNA.md: loaded {size} of 32768 bytes. Warning threshold: 8192.",
        )
    assert (root / "LUNA.md").read_bytes() == data


@pytest.mark.parametrize("first_size", [32767, 32768])
def test_shared_limit(project, monkeypatch, first_size):
    assembler, root = project
    monkeypatch.setattr(assembler, "_sources", ("LUNA.md", "second.md"))
    (root / "LUNA.md").write_bytes(b"x" * first_size)
    second = root / "second.md"
    second.write_bytes("Д".encode())
    if first_size == 32768:
        block_open(monkeypatch, second)
    assert assembler.assemble().memory == (
        ContextBlock("LUNA.md", "x" * first_size),
        ContextBlock("second.md", "", truncated=True),
    )
    assert len(assembler.warnings) == 1
    assert "second.md" in assembler.warnings[0]


def block_open(monkeypatch, forbidden):
    original = os.open

    def guarded(path, *args, **kwargs):
        assert path != forbidden
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", guarded)


def test_bounded_read(project, monkeypatch):
    assembler, root = project
    source = root / "LUNA.md"
    source.write_bytes(b"a" * 65536)
    sizes = []
    counts = []
    descriptors = []
    original = os.read

    def read(fd, size):
        sizes.append(size)
        descriptors.append(fd)
        assert 0 < size <= 32769
        chunk = original(fd, min(size, 8192))
        counts.append(len(chunk))
        return chunk

    monkeypatch.setattr(os, "read", read)
    assert assembler.assemble().memory == (ContextBlock("LUNA.md", "a" * 32768, True),)
    assert max(sizes) <= 32769 and sum(counts) <= 32769
    with pytest.raises(OSError):
        os.fstat(descriptors[0])


@pytest.mark.parametrize("data", [None, b"", b" \t\n"])
def test_missing_or_blank(project, data):
    assembler, root = project
    source = root / "LUNA.md"
    if data is not None:
        source.write_bytes(data)
    assert assembler.assemble().memory == ()
    assert assembler.warnings == ()
    assert (source.read_bytes() if source.exists() else None) == data


@pytest.mark.parametrize(
    "failure",
    ["invalid", "invalid_before_split", "incomplete", "directory", "fifo", "escape", "permission"],
)
def test_unavailable_source(project, monkeypatch, failure):
    assembler, root = project
    source = root / "LUNA.md"
    secret = "private contents"
    if failure in ("invalid", "invalid_before_split", "incomplete"):
        suffix = {
            "invalid": b"\xff",
            "invalid_before_split": b"\xff" + b"a" * 32768,
            "incomplete": b"\xd0",
        }[failure]
        source.write_bytes(secret.encode() + suffix)
    elif failure == "permission":
        source.touch()
        original = os.open

        def denied(path, *args, **kwargs):
            if path == source:
                raise PermissionError(secret)
            return original(path, *args, **kwargs)

        monkeypatch.setattr(os, "open", denied)
    else:
        if failure == "fifo":
            if not hasattr(os, "mkfifo"):
                pytest.skip("no POSIX FIFOs")
            os.mkfifo(source)
        elif failure == "directory":
            source.mkdir()
        else:
            outside = root.parent / "secret.md"
            outside.write_text(secret)
            try:
                source.symlink_to(outside)
            except OSError:
                pytest.skip("symlinks unavailable")
        block_open(monkeypatch, source.resolve())
    assert assembler.assemble().memory == ()
    assert len(assembler.warnings) == 1
    assert "LUNA.md" in assembler.warnings[0]
    assert secret not in repr(assembler.warnings)
    if source.is_dir():
        source.rmdir()
    else:
        source.unlink()
    assert assembler.assemble().memory == ()
    assert assembler.warnings == ()


def test_missing_system_prompt_is_fatal(project, tmp_path):
    assembler, _ = project
    (tmp_path / "procedures" / "main_agent.en.md").unlink()
    with pytest.raises(FileNotFoundError):
        assembler.assemble()


def test_truncated_whitespace_prefix_is_an_empty_marker(project):
    assembler, root = project
    (root / "LUNA.md").write_bytes(b" " * 32769)
    assert assembler.assemble().memory == (ContextBlock("LUNA.md", "", truncated=True),)
    assert len(assembler.warnings) == 1
    assert "32768" in assembler.warnings[0]


def test_file_replaced_between_stat_and_open(project, monkeypatch):
    assembler, root = project
    source = root / "LUNA.md"
    source.write_bytes(b"original")
    replacement = root / "replacement"
    replacement.write_bytes(b"unexpected replacement")
    original = os.open

    def swap_before_open(path, flags):
        replacement.replace(path)
        return original(path, flags)

    monkeypatch.setattr(os, "open", swap_before_open)
    assert assembler.assemble().memory == ()
    assert len(assembler.warnings) == 1


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no POSIX FIFOs")
def test_fifo_replacing_regular_file_cannot_block(project, monkeypatch):
    assembler, root = project
    source = root / "LUNA.md"
    source.touch()
    original = os.open

    def replace_with_fifo(path, flags):
        assert flags & os.O_NONBLOCK
        path.unlink()
        os.mkfifo(path)
        return original(path, flags)

    monkeypatch.setattr(os, "open", replace_with_fifo)
    assert assembler.assemble().memory == ()
    assert len(assembler.warnings) == 1
