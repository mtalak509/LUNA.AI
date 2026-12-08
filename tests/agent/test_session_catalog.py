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


def test_abandoned_turn_is_recovered_once(tmp_path):
    import subprocess
    import sys

    from core.agent.ownership import Ownership

    catalog = Catalog(tmp_path / "home/sessions")
    record = catalog.create("standalone")
    script = """
from core.agent.catalog import Catalog
from core.agent.ownership import Ownership
import os, sys
from pathlib import Path
catalog = Catalog(Path(sys.argv[1]))
guard = Ownership(catalog).acquire(sys.argv[2])
catalog.update(catalog.read(sys.argv[2]), turn_status="running")
print("ready", flush=True)
input()
os._exit(9)
"""
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(catalog.root), record.session_id],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout.readline().strip() == "ready"
        owner = Ownership(catalog)
        assert owner.observe(record.session_id).turn_status == "running"
        with pytest.raises(RuntimeError, match="busy"):
            owner.acquire(record.session_id)
        process.communicate("\n", timeout=10)
        recovered = owner.observe(record.session_id)
        assert recovered.turn_status == "interrupted"
        assert owner.observe(record.session_id).revision == recovered.revision
    finally:
        process.kill()
        process.wait()


def test_cutover_recovers_quarantined_data_and_preserves_other_files(tmp_path):
    from core.agent.cutover import retire_legacy

    home = tmp_path / "home"
    catalog = Catalog(home / "sessions")
    entry = catalog.create("standalone")
    old = catalog.root / uuid.uuid4().hex
    (old / "workspace").mkdir(parents=True)
    (home / "cli/dev/workspace").mkdir(parents=True)
    (home / "cli/history").write_text("old prompt")
    (home / "cli/keep.txt").write_text("keep")
    tomb = catalog.root / (".legacy-" + uuid.uuid4().hex)
    tomb.mkdir()
    retire_legacy(home)
    (home / "cli/history").write_text("new prompt")
    staging = catalog.root / ".creating-ab12_cd3"
    staging.mkdir()
    retire_legacy(home)
    assert (home / "cli/history").read_text() == "new prompt"
    assert (home / "cli/keep.txt").read_text() == "keep"
    assert not staging.exists()
    assert entry.workspace.is_dir() and not old.exists() and not tomb.exists()
