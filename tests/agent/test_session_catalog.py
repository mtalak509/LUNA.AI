import uuid

import pytest

from core.agent.catalog import Catalog, cleanup_legacy


def test_project_listing_rebind_delete(tmp_path, session_home):
    home = session_home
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
    rebound = catalog.rebind(first.session_id, moved)
    assert rebound.model_binding == first.model_binding
    catalog.delete(first.session_id)
    assert moved.is_dir() and catalog.read(second.session_id).workspace == project
    with pytest.raises(KeyError):
        catalog.read("../sessions")


def test_legacy_cleanup_preserves_new_and_unrecognised(session_home):
    home = session_home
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


def test_abandoned_turn_is_recovered_once(session_home):
    import subprocess
    import sys

    from core.agent.ownership import Ownership

    catalog = Catalog(session_home / "sessions")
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


def test_cutover_recovers_quarantined_data_and_preserves_other_files(session_home):
    from core.agent.cutover import retire_legacy

    home = session_home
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


def test_binding_lifecycle(tmp_path, monkeypatch):
    import json

    from core.config import SetupDraft, load_settings, save_settings

    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    home = tmp_path / "catalog-home"
    catalog = Catalog(home / "sessions")
    with pytest.raises(ValueError, match="luna setup"):
        catalog.create("standalone")
    assert not catalog.list()

    draft = SetupDraft(load_settings(home))
    draft.edit("ollama")
    draft.use_anonymous()
    draft.select_default("a/full:id")
    a = save_settings(home, draft).default_model
    with catalog.creating("standalone") as first_attachment:
        pass
    draft = SetupDraft(load_settings(home))
    draft.edit("ollama")
    draft.select_default("b")
    b = save_settings(home, draft).default_model
    first_turn = catalog.update(catalog.read(first_attachment.session_id), permission_mode="plan")
    reopened = Catalog(catalog.root).read(first_turn.session_id)
    reset_session = catalog.create("standalone")
    assert first_attachment.model_binding == first_turn.model_binding == a
    assert reopened.model_binding == a and reset_session.model_binding == b

    path = reopened.root / "session.json"
    data = json.loads(path.read_text())
    assert data["format"] == "luna.session.v2"
    assert set(data["model_binding"]) == {"provider", "model_id", "api_type", "base_url"}
    del data["model_binding"]["model_id"]
    path.write_text(json.dumps(data))
    with pytest.raises(KeyError):
        catalog.read(first_turn.session_id)
    del data["model_binding"]
    data["format"] = "luna.session.v1"
    path.write_text(json.dumps(data))
    legacy = catalog.read(first_turn.session_id)
    assert legacy.model_binding is None
    catalog.update(legacy, turn_status="interrupted")
    assert catalog.read(first_turn.session_id).model_binding is None
