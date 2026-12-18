"""Serialize snapshots and publish a pair of files using a private undo journal."""

from __future__ import annotations

import hashlib
import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

if TYPE_CHECKING:
    from core.config import SetupDraft

_JOURNAL = ".settings.rollback"


def _windows_fd(path: Path, *, write: bool = False, exclusive: bool = False) -> int:
    if sys.platform != "win32":
        raise OSError("Windows file handles are unavailable on this platform")

    import msvcrt

    import pywintypes
    import win32api
    import win32con
    import win32file
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    user, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
    sid = win32security.ConvertSidToStringSid(user)
    security = pywintypes.SECURITY_ATTRIBUTES()
    from_sddl = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor
    security.SECURITY_DESCRIPTOR = from_sddl(
        f"O:{sid}D:P(A;;FA;;;{sid})", win32security.SDDL_REVISION_1
    )
    handle = win32file.CreateFile(
        str(path),
        win32con.GENERIC_READ | win32con.READ_CONTROL | (win32con.GENERIC_WRITE if write else 0),
        win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
        security,
        win32con.CREATE_NEW if exclusive else win32con.OPEN_ALWAYS,
        win32file.FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    try:
        if win32file.GetFileInformationByHandle(handle)[0] & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Invalid private file path")
        descriptor = win32security.GetSecurityInfo(
            handle,
            win32security.SE_FILE_OBJECT,
            win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
        )
        acl = descriptor.GetSecurityDescriptorDacl()
        if (
            descriptor.GetSecurityDescriptorOwner() != user
            or acl is None
            or any(
                acl.GetAce(i)[0][0] != win32security.ACCESS_ALLOWED_ACE_TYPE
                or acl.GetAce(i)[2] != user
                for i in range(acl.GetAceCount())
            )
        ):
            raise ValueError(f"{path} must grant access only to the current Windows user")
        return msvcrt.open_osfhandle(
            handle.Detach(), (os.O_RDWR if write else os.O_RDONLY) | os.O_BINARY
        )
    finally:
        if handle:
            handle.Close()


def private_fd(path: Path, *, write: bool = False, exclusive: bool = False) -> int:
    if path.is_symlink():
        raise ValueError("Invalid private file path")
    if sys.platform == "win32":
        return _windows_fd(path, write=write, exclusive=exclusive)
    flags = (os.O_RDWR if write else os.O_RDONLY) | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(path, flags | (os.O_EXCL if exclusive else 0), 0o600)
    info = os.fstat(fd)
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
        or info.st_nlink != 1
    ):
        os.close(fd)
        raise ValueError(f"{path} must belong to the current user with mode 0600")
    return fd


def read_private(path: Path) -> bytes:
    with os.fdopen(private_fd(path), "rb") as stream:
        return stream.read()


def _sync(home: Path) -> None:
    if sys.platform != "win32":
        fd = os.open(home, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _write(path: Path, data: bytes) -> None:
    with os.fdopen(private_fd(path, write=True, exclusive=True), "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _publish(path: Path, data: bytes | None) -> None:
    if data is None:
        path.unlink(missing_ok=True)
        return
    stage = path.with_name(f".settings-{uuid4().hex}.tmp")
    try:
        _write(stage, data)
        os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)


def _snapshot(home: Path) -> bytes:
    config = home / "config.toml"
    env = home / ".env"
    # A zero length marks a missing file. Each present file adds a prefix byte.
    first = b"1" + config.read_bytes() if config.exists() else b""
    second = b"1" + read_private(env) if env.exists() else b""
    return len(first).to_bytes(8, "big") + first + second


def revision(home: Path) -> bytes:
    return hashlib.sha256(_snapshot(home)).digest()


def _recover(home: Path) -> None:
    journal = home / _JOURNAL
    if not journal.exists():
        return
    data = read_private(journal)
    checksum, raw = data[:32], data[32:]
    boundary = 8 + int.from_bytes(raw[:8], "big")
    if hashlib.sha256(raw).digest() != checksum or len(raw) < 8 or boundary > len(raw):
        raise ValueError("Invalid settings recovery journal")
    for name, part in ((".env", raw[boundary:]), ("config.toml", raw[8:boundary])):
        _publish(home / name, part[1:] if part else None)
    _sync(home)
    journal.unlink()
    _sync(home)


@contextmanager
def settings_lock(home: Path) -> Iterator[None]:
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(private_fd(home / ".settings.lock", write=True), "r+b") as stream:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_EX)
        for name in ("config.toml", ".env", _JOURNAL):
            path = home / name
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError(f"Invalid settings path: {name}")
        _recover(home)
        yield


def commit_settings(home: Path, draft: SetupDraft) -> None:
    with settings_lock(home):
        original = _snapshot(home)
        if hashlib.sha256(original).digest() != draft.revision:
            raise ValueError("Settings changed. Reopen setup.")
        toml = draft.serialize()
        env = home / ".env"
        data = draft.serialize_credentials(read_private(env) if env.exists() else b"")
        config = home / "config.toml"
        if draft.legacy and config.exists():
            backup = home / "config.toml.bak"
            if backup.exists() or backup.is_symlink():
                backup = home / f"config.toml.bak.{uuid4().hex}"
            _write(backup, config.read_bytes())
        journal = home / _JOURNAL
        _publish(journal, draft.revision + original)
        _sync(home)
        try:
            _publish(env, data)
            _publish(config, toml)
            _sync(home)
            journal.unlink()
        except Exception:
            _recover(home)
            raise
        _sync(home)
