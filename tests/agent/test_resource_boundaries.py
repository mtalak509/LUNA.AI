from pathlib import Path

import pytest

from core.agent.tools.fs_paths import FileAccessError, PathScope, validate_project_root


def test_resources_resolve_for_the_calling_session(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    home = project / ".luna"
    for uid in ("a", "b"):
        root = home / "sessions" / uid
        scope = PathScope(agent_scope="main", workspace_path=project, session_root=root, home=home)
        assert scope.resolve_read("report") == project / "report"
        assert scope.resolve_read("luna://attachments/report") == root / "attachments/report"
        with pytest.raises(FileAccessError):
            scope.resolve_write("luna://attachments/report")
        for path in [".luna", ".luna/sessions/b", "luna://attachments/../b"]:
            with pytest.raises(FileAccessError):
                scope.resolve_read(path)
        assert scope.resolve_read("subagents/file") == project / "subagents/file"
        with pytest.raises(FileAccessError):
            scope.resolve_write(".")
    with pytest.raises(FileAccessError):
        validate_project_root(home, home)


def test_service_symlinks_and_workspace_aliases(tmp_path: Path) -> None:
    home = tmp_path / ".luna"
    root = home / "sessions/a"
    root.mkdir(parents=True)
    (tmp_path / "alias").symlink_to(home, target_is_directory=True)
    (root / "attachments").symlink_to(tmp_path, target_is_directory=True)
    scope = PathScope(agent_scope="main", workspace_path=tmp_path, session_root=root, home=home)
    with pytest.raises(FileAccessError):
        scope.resolve_read("alias/sessions/a")
    with pytest.raises(FileAccessError):
        scope.resolve_read("luna://attachments/report")


def test_search_prunes_home_in_project_and_keeps_managed_workspace_readable(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    home = project / "service"
    root = home / "sessions/a"
    managed = root / "workspace"
    managed.mkdir(parents=True)
    (managed / "report").write_text("managed")
    (project / "report").write_text("project")
    (project / "alias").symlink_to(home, target_is_directory=True)
    scope = PathScope(agent_scope="main", workspace_path=project, session_root=root, home=home)
    assert [p.name for p in scope.entries(".")] == ["report"]
    assert list(scope.files(".", "**/*")) == [project / "report"]
    managed_scope = PathScope(
        agent_scope="main", workspace_path=managed, session_root=root, home=home
    )
    assert managed_scope.resolve_read("report").read_text() == "managed"


def test_session_attachment_keeps_its_original_and_project_namesake(tmp_path: Path) -> None:
    from core.agent.workspace import WorkspaceManager

    project = tmp_path / "project"
    project.mkdir()
    first = WorkspaceManager(workspace_path=project, session_root=tmp_path / "sessions/a")
    second = WorkspaceManager(workspace_path=project, session_root=tmp_path / "sessions/b")
    first.save("report", b"project")
    first.attach("report", b"source")
    address = "luna://attachments/report"
    assert first.scope.resolve_read(address).read_bytes() == b"source"
    assert first.scope.resolve_read("report").read_bytes() == b"project"
    assert second.list_attachments() == []
    assert not second.scope.resolve_read(address).exists()
    with pytest.raises(FileAccessError):
        first.scope.resolve_write(address)
