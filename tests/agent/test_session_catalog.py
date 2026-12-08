from pathlib import Path
import uuid

import pytest

from core.agent.catalog import Catalog, cleanup_legacy


def test_project_listing_rebind_delete(tmp_path):
    home = tmp_path / ".luna"
    project = tmp_path / "p"
    project.mkdir()
    root = home / "sessions"
    catalog = Catalog(root)
    first, second = [catalog.create("standalone", project) for _ in range(2)]
    managed = catalog.create("standalone")
    assert managed.workspace.is_dir()
    catalog = Catalog(root)
    assert [r.session_id for r in catalog.list(project)] == [second.session_id, first.session_id]
    moved = project.rename(tmp_path / "moved")
    assert not catalog.read(first.session_id).workspace.is_dir()
    catalog.rebind(first.session_id, moved)
    catalog.delete(first.session_id)
    assert moved.is_dir() and catalog.read(second.session_id).workspace == project
    with pytest.raises(KeyError):
        catalog.read("../sessions")


def test_legacy_cleanup_preserves_new_and_unrecognised(tmp_path):
    home = tmp_path / "home"
    catalog = Catalog(home / "sessions")
    new = catalog.create("standalone")
    old = catalog.root / uuid.uuid4().hex
    (old / "workspace").mkdir(parents=True)
    other = catalog.root / uuid.uuid4().hex
    (other / "workspace").mkdir(parents=True)
    (other / "session.json").write_text("incomplete")
    (home / "cli/dev/workspace").mkdir(parents=True)
    for _ in range(2):
        cleanup_legacy(home)
    assert new.workspace.exists() and other.exists()
    assert not old.exists() and not (home / "cli/dev").exists()
