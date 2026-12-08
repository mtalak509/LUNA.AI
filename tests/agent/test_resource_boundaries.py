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


def test_paths_cannot_enter_reserved_home_then_return_to_project(tmp_path: Path) -> None:
    project = tmp_path / "project"
    home = project / ".luna"
    home.mkdir(parents=True)
    (home / "back").symlink_to(project, target_is_directory=True)
    (project / "alias").symlink_to(home, target_is_directory=True)
    scope = PathScope(
        agent_scope="main", workspace_path=project, session_root=home / "sessions/a", home=home
    )
    for name in [".luna/back/report", "alias/back/report"]:
        with pytest.raises(FileAccessError):
            scope.resolve_read(name)


def test_host_upload_cannot_import_another_sessions_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.agent.workspace import WorkspaceManager

    home = tmp_path / ".luna"
    monkeypatch.setattr("core.agent.tools.fs_paths.LUNA_HOME", home)
    project = tmp_path / "project"
    project.mkdir()
    first = WorkspaceManager(workspace_path=project, session_root=home / "sessions/a")
    second = WorkspaceManager(workspace_path=project, session_root=home / "sessions/b")
    first.attach("notes", b"private")
    with pytest.raises(FileAccessError):
        second.attach_from_host(first.open_attachment("notes"))
    assert second.list_attachments() == []


async def test_follow_real_spill_and_artifact_addresses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from core.agent.tools import files_tools, tool_output
    from core.agent.tools.delegation_tools import _list_artifacts

    project = tmp_path / "project"
    project.mkdir()
    home = project / ".luna"
    monkeypatch.setattr("core.agent.tools.fs_paths.LUNA_HOME", home)
    session = home / "sessions/a"
    worker = session / "subagents/abc"
    (worker / "artifacts").mkdir(parents=True)
    (worker / "artifacts/result").write_text("deliverable")
    context = SimpleNamespace(
        workspace_path=project, session_root=session, agent_scope="main", subagent_path=None
    )
    runtime = SimpleNamespace(context=context)
    monkeypatch.setattr(files_tools, "get_runtime", lambda: runtime)
    monkeypatch.setattr(tool_output, "get_runtime", lambda: runtime)
    for directory in ("attachments", "outputs", "subagents"):
        (project / directory).mkdir()
        (project / directory / "marker").write_text(directory)
        assert await files_tools.read.ainvoke({"path": f"{directory}/marker"}) == directory
    source = project / "source"
    source.write_text("".join(f"match {i}\n" for i in range(2300)))
    result = await files_tools.grep.ainvoke({"pattern": "match", "path": "source"})
    address = next(word for word in result.split() if word.startswith("luna://outputs/"))
    page = await files_tools.read.ainvoke({"path": address, "offset": 2251, "limit": 1})
    assert "source:2251: match 2250" in page
    (artifact,) = _list_artifacts(worker, session)
    assert await files_tools.read.ainvoke({"path": artifact}) == "deliverable"
    context.agent_scope = "subagent"
    context.subagent_path = worker
    with pytest.raises(FileAccessError):
        await files_tools.read.ainvoke({"path": address})
    with pytest.raises(FileAccessError):
        await files_tools.read.ainvoke({"path": artifact})


@pytest.mark.parametrize("redirected", [False, True])
def test_managed_workspace_under_linked_home(tmp_path: Path, redirected: bool) -> None:
    actual = tmp_path / "actual"
    root = actual / "sessions/a"
    root.mkdir(parents=True)
    home = tmp_path / "linked"
    home.symlink_to(actual, target_is_directory=True)
    workspace = home / "sessions/a/workspace"
    if redirected:
        workspace.symlink_to(tmp_path, target_is_directory=True)
        with pytest.raises(FileAccessError):
            PathScope(agent_scope="main", workspace_path=workspace, session_root=root, home=home)
    else:
        workspace.mkdir()
        scope = PathScope(
            agent_scope="main", workspace_path=workspace, session_root=root, home=home
        )
        assert scope.resolve_write("report") == root / "workspace/report"
