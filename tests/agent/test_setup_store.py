import os
import stat
from pathlib import Path

import pytest

from core import config
from core.credentials import resolve_key

P = "openai_compatible"
A, B, C = ("https://" + name + "/v1" for name in "abc")
KEY = "OPENAI_COMPATIBLE_API_KEY"
URL = "OPENAI_COMPATIBLE_BASE_URL"


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in (KEY, URL):
        monkeypatch.delenv(name, raising=False)
    draft = config.SetupDraft(config.load_settings(tmp_path))
    draft.edit(P, A)
    draft.set_key("first")
    draft.select_default("org/model")
    config.save_settings(tmp_path, draft)
    return tmp_path


def test_destination_change(home, monkeypatch):
    monkeypatch.setenv(KEY, "env")
    cfg = config.load_settings(home)
    assert cfg.active_sources[P] == (KEY,)
    assert cfg.providers[P].api_key.get_secret_value() == "env"
    draft = config.SetupDraft(cfg)
    sent_requests = []
    draft.edit(P, B)
    assert draft.credential_state == "detached"
    with pytest.raises(ValueError):
        sent_requests.append(draft.connection())
    assert sent_requests == []
    draft.use_environment()
    assert draft.connection().api_key.get_secret_value() == "env"
    draft.select_default("org/model")
    config.save_settings(home, draft)
    draft = config.SetupDraft(config.load_settings(home))
    draft.edit(P, C)
    assert draft.credential_state == "detached"
    draft.use_anonymous()
    with pytest.raises(ValueError, match="select"):
        config.save_settings(home, draft)
    draft.select_default("org/model")
    reloaded_anonymous = config.save_settings(home, draft).providers[P]
    assert resolve_key(reloaded_anonymous, home) is None
    assert KEY not in (home / ".env").read_text()


def test_override(home, monkeypatch):
    monkeypatch.setenv(URL, B)
    monkeypatch.setenv(KEY, "env")
    cfg = config.load_settings(home)
    assert cfg.active_sources[P] == (URL,)
    draft = config.SetupDraft(cfg)
    assert draft.edit(P).api_key is None
    assert draft.credential_state == "detached"
    draft.use_environment()
    assert draft.requires_reselection
    draft.select_default("chosen")
    saved = config.save_settings(home, draft)
    assert saved.stored_providers[P].base_url == A
    assert config.require_default(saved).base_url == B
    monkeypatch.delenv(URL)
    assert config.load_settings(home).providers[P].api_key is None


def test_rotation_and_protocol(home):
    draft = config.SetupDraft(config.load_settings(home))
    draft.edit(P)
    draft.set_key("rotated'\\value")
    saved = config.save_settings(home, draft)
    assert saved.providers[P].api_key.get_secret_value() == "rotated'\\value"
    assert "rotated" not in (home / "config.toml").read_text()
    draft = config.SetupDraft(saved)
    with pytest.raises(ValueError, match="default"):
        draft.remove(P)
    draft.edit(P, api_type="responses")
    assert draft.requires_reselection
    with pytest.raises(ValueError, match="select"):
        config.save_settings(home, draft)
    draft.select_default("org/model")
    assert config.require_default(config.save_settings(home, draft)).api_type == "responses"


def test_legacy(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    raw = b'enabled_tools = []\n[http]\nretries = 7\n[ollama]\nllm_model = "old"\n'
    path.write_bytes(raw)
    monkeypatch.setenv("HTTP_RETRIES", "4")
    from core.credentials import read_credentials

    read_credentials(tmp_path)
    env = tmp_path / ".env"
    env.write_text("# other\nOTHER=untouched\n")
    (tmp_path / "config.toml.bak").write_bytes(b"existing")
    draft = config.SetupDraft(config.load_settings(tmp_path))
    draft.edit(P, A)
    draft.use_anonymous()
    cfg = config.save_settings(tmp_path, draft)
    assert list(cfg.providers) == [P] and cfg.enabled_tools == []
    assert env.read_text() == "# other\nOTHER=untouched\n"
    assert (tmp_path / "config.toml.bak").read_bytes() == b"existing"
    assert raw in [p.read_bytes() for p in tmp_path.glob("config.toml.bak*")]
    monkeypatch.delenv("HTTP_RETRIES")
    assert config.load_settings(tmp_path).http.retries == 7


@pytest.mark.parametrize("failure", [OSError, KeyboardInterrupt])
def test_failed_replace(home, monkeypatch, failure):
    paths = [home / ".env", home / "config.toml"]
    original_files = [path.read_bytes() for path in paths]
    draft = config.SetupDraft(config.load_settings(home))
    draft.edit(P, B)
    draft.set_key("second")
    draft.select_default("new")
    replace = os.replace
    seen = []

    def interrupt(src, dst):
        if Path(dst) in paths:
            seen.append(dst)
            if len(seen) == 2:
                raise failure()
        replace(src, dst)

    monkeypatch.setattr(os, "replace", interrupt)
    with pytest.raises(failure):
        config.save_settings(home, draft)
    if failure is OSError:
        assert [path.read_bytes() for path in paths] == original_files
    for _ in range(2):
        assert config.require_default(config.load_settings(home)).base_url == A
    assert [path.read_bytes() for path in paths] == original_files


def test_stale(home):
    stale = config.SetupDraft(config.load_settings(home))
    draft = config.SetupDraft(config.load_settings(home))
    draft.edit(P)
    draft.set_key("new")
    config.save_settings(home, draft)
    with pytest.raises(ValueError, match="changed"):
        config.save_settings(home, stale)


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
@pytest.mark.parametrize("name", [".env", "config.toml", ".settings.lock", ".settings.rollback"])
def test_symlink_and_modes(home, name):
    for path in home.iterdir():
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    path = home / name
    path.unlink(missing_ok=True)
    path.symlink_to(home / "absent")
    with pytest.raises((ValueError, OSError)):
        config.load_settings(home)
    assert not (home / "absent").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL")
def test_windows_acl(home):
    from core.settings_store import _windows_fd

    for path in home.iterdir():
        os.close(_windows_fd(path))


def test_new_file_key_does_not_authorize_old_environment(home, monkeypatch):
    monkeypatch.setenv(KEY, "old")
    draft = config.SetupDraft(config.load_settings(home))
    draft.edit(P, B)
    draft.set_key("fresh")
    assert draft.connection().api_key.get_secret_value() == "fresh"
    draft.select_default("new")
    saved = config.save_settings(home, draft)
    assert saved.providers[P].api_key.get_secret_value() == "fresh"
    assert KEY not in saved.active_sources[P]


def test_stale_snapshot_cannot_read_another_endpoints_key(home):
    cfg = config.load_settings(home)
    draft = config.SetupDraft(cfg)
    draft.edit(P, B)
    draft.set_key("fresh")
    draft.select_default("new")
    config.save_settings(home, draft)
    assert resolve_key(cfg.providers[P], home) is None


def test_override_during_edit(home, monkeypatch):
    draft = config.SetupDraft(config.load_settings(home))
    draft.edit(P)
    monkeypatch.setenv(URL, B)
    with pytest.raises(ValueError):
        draft.connection()
    assert draft.credential_state == "detached"
    with pytest.raises(ValueError):
        config.save_settings(home, draft)


def test_concurrent_reader(home, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    draft = config.SetupDraft(config.load_settings(home))
    draft.edit(P, B)
    draft.set_key("next")
    draft.select_default("new")
    replaced, resume = Event(), Event()
    replace = os.replace

    def pause_after_key(src, dst):
        replace(src, dst)
        if Path(dst) == home / ".env":
            replaced.set()
            assert resume.wait(5)

    monkeypatch.setattr(os, "replace", pause_after_key)
    with ThreadPoolExecutor() as pool:
        writer = pool.submit(config.save_settings, home, draft)
        assert replaced.wait(5)
        reader = pool.submit(config.load_settings, home)
        try:
            with pytest.raises(TimeoutError):
                reader.result(timeout=0.1)
        finally:
            resume.set()
        assert writer.result().providers == reader.result().providers


def test_corrupt_journal_fails_closed(home):
    journal = home / ".settings.rollback"
    from core.settings_store import private_fd

    with os.fdopen(private_fd(journal, write=True), "wb") as stream:
        stream.write(bytes(8))
    with pytest.raises(ValueError, match="journal"):
        config.load_settings(home)
    assert (home / "config.toml").exists()


def test_new_provider_changed_before_first_save(tmp_path, monkeypatch):
    monkeypatch.delenv(URL, raising=False)
    monkeypatch.setenv(KEY, "previous")
    draft = config.SetupDraft(config.load_settings(tmp_path))
    draft.edit(P, A)
    draft.use_environment()
    original = draft.connection()
    monkeypatch.delenv(KEY)
    draft.edit(P, B)
    draft.set_key("replacement")
    draft.select_default("new")
    config.save_settings(tmp_path, draft)
    monkeypatch.setenv(KEY, "previous")
    reloaded = config.load_settings(tmp_path)
    connection = reloaded.providers[P]
    assert connection.api_key.get_secret_value() == "replacement"
    assert resolve_key(connection, tmp_path) == connection.api_key
    assert resolve_key(original, tmp_path) is None
    assert KEY not in reloaded.active_sources[P]


def test_anonymous_requires_authorized_destination(home):
    draft = config.SetupDraft(config.load_settings(home))
    draft.edit(P)
    draft.use_anonymous()
    config.save_settings(home, draft)
    path = home / "config.toml"
    path.write_text(
        "\n".join(
            line for line in path.read_text().splitlines() if not line.startswith("credential_url")
        )
    )
    cfg = config.load_settings(home)
    with pytest.raises(ValueError, match="setup"):
        config.require_default(cfg)
    draft = config.SetupDraft(cfg)
    draft.edit(P)
    assert draft.credential_state == "detached"
    with pytest.raises(ValueError):
        draft.connection()


def test_removed_provider_requires_fresh_environment_consent(home, monkeypatch):
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.setenv(KEY, "previous")
    draft = config.SetupDraft(config.load_settings(home))
    draft.edit(P)
    draft.use_environment()
    draft.edit("ollama")
    draft.use_anonymous()
    draft.select_default("local")
    config.save_settings(home, draft)
    draft = config.SetupDraft(config.load_settings(home))
    draft.remove(P)
    config.save_settings(home, draft)

    monkeypatch.delenv(KEY)
    draft = config.SetupDraft(config.load_settings(home))
    draft.edit(P, B)
    draft.set_key("replacement")
    config.save_settings(home, draft)
    monkeypatch.setenv(KEY, "previous")
    cfg = config.load_settings(home)
    item = cfg.providers[P]
    assert KEY not in cfg.active_sources[P]
    assert item.api_key.get_secret_value() == "replacement"
    assert resolve_key(item, home) == item.api_key


@pytest.mark.parametrize("default_first", [True, False])
def test_repair_overrides_independently(home, monkeypatch, default_first):
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    draft = config.SetupDraft(config.load_settings(home))
    draft.edit("ollama")
    draft.set_key("local")
    original = config.save_settings(home, draft)
    monkeypatch.setenv(URL, B)
    monkeypatch.setenv("OLLAMA_BASE_URL", C)
    order = [P, "ollama"] if default_first else ["ollama", P]
    for index, provider in enumerate(order):
        draft = config.SetupDraft(config.load_settings(home))
        assert draft.edit(provider).api_key is None
        draft.use_anonymous()
        assert draft.requires_reselection == (provider == P)
        if provider == P:
            with pytest.raises(ValueError, match="select"):
                config.save_settings(home, draft)
            draft.select_default("updated")
        cfg = config.save_settings(home, draft)
        if index == 0:
            other = order[1]
            assert cfg.stored_providers[other] == original.stored_providers[other]
            assert cfg.providers[other].api_key is None
            if not default_first:
                with pytest.raises(ValueError):
                    config.require_default(cfg)
    assert config.require_default(cfg).base_url == B
