"""Read provider keys through a handle to an owner-only credentials file."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

from dotenv import dotenv_values


def _windows_fd(path: Path) -> int:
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
        win32con.GENERIC_READ | win32con.READ_CONTROL,
        win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
        security,
        win32con.OPEN_ALWAYS,
        win32con.FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    try:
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
        return msvcrt.open_osfhandle(handle.Detach(), os.O_RDONLY | os.O_BINARY)
    finally:
        if handle:
            handle.Close()


def read_credentials(home: Path) -> dict[str, str]:
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = home / ".env"
    if sys.platform == "win32":
        fd = _windows_fd(path)
    else:
        fd = os.open(path, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"{path} must be a regular file")
        if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError(f"{path} must belong to the current user with mode 0600")
        return {
            key.upper(): value
            for key, value in dotenv_values(stream=stream, interpolate=False).items()
            if value is not None
        }
