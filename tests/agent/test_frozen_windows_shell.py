"""Frozen Windows dispatch and child protocol, exercised without Windows."""

import io
import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core.agent.shell import _windows_bootstrap as helper
from core.agent.shell import windows_process as backend


def test_frozen_reentry_is_private_and_uses_no_interpreter_flags(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    argv = backend._powershell_argv("pwsh.exe", "echo привет")
    assert backend._bootstrap_argv(argv) == [
        sys.executable,
        "--luna-shell-helper",
        json.dumps(argv),
    ]


@pytest.mark.parametrize("release", [b"", b"\x00", b"\x01"])
def test_frozen_gate(monkeypatch, release):
    argv = backend._powershell_argv("powershell.exe", "echo hello")
    events = io.BytesIO()
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(release)))
    monkeypatch.setattr(sys, "stderr", SimpleNamespace(buffer=events))
    native = Mock(return_value={"PATH": "host"})
    monkeypatch.setattr(helper, "_native_environment", native)
    launch = Mock()
    launch.return_value.wait.return_value = 7
    monkeypatch.setattr(helper.subprocess, "Popen", launch)
    result = helper.run_frozen_helper([json.dumps(argv)])
    if release == b"\x01":
        assert result == 7
        assert events.getvalue() == b"READY\nOK\n"
        launch.assert_called_once_with(
            argv,
            stdin=helper.subprocess.DEVNULL,
            stderr=helper.subprocess.STDOUT,
            env={"PATH": "host"},
        )
    else:
        assert result == 125
        assert events.getvalue() == b"READY\n"
        native.assert_not_called()
        launch.assert_not_called()


@pytest.mark.parametrize("args", [[], ["invalid"], ["null"], ["[]"], ['["python", "-c", "pass"]']])
def test_invalid_helper_input_cannot_launch(monkeypatch, args):
    launch = Mock()
    monkeypatch.setattr(helper.subprocess, "Popen", launch)
    assert helper.run_frozen_helper(args) == 125
    launch.assert_not_called()


def test_bundle_paths_are_removed_only_for_child(tmp_path, monkeypatch):
    root = tmp_path / "dist"
    host = tmp_path / "dist-backup"
    path = helper.os.pathsep.join(map(str, [root, root / "bin", host]))
    monkeypatch.setenv("PATH", path)
    monkeypatch.setattr(sys, "_MEIPASS", str(root), raising=False)
    reset = Mock()
    monkeypatch.setattr(helper, "_reset_dll_directory", reset)
    assert helper._native_environment()["PATH"] == str(host)
    reset.assert_called_once_with()
    assert helper.os.environ["PATH"] == path


@pytest.mark.parametrize("encoded", ["!", "YQ==", "ANg="])
def test_malformed_encoded_command_cannot_reach_gate(monkeypatch, encoded):
    gate = Mock()
    monkeypatch.setattr(helper, "_run", gate)
    argv = ["pwsh.exe", *helper.POWERSHELL_FLAGS, encoded]
    assert helper.run_frozen_helper([json.dumps(argv)]) == 125
    gate.assert_not_called()
