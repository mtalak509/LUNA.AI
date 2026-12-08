"""Session file browsing and downloads."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from core.agent.tools.fs_paths import FileAccessError, PathScope

from ._deps import session_paths

router = APIRouter()

_MAX_DEV_FILE_BYTES = 1_048_576  # 1 MiB — лимит чтения файла через dev-эндпоинт


def _scope(paths: tuple[Path, Path] = Depends(session_paths)) -> PathScope:
    return PathScope(agent_scope="main", workspace_path=paths[0], session_root=paths[1])


def _resolve(scope: PathScope, path: str) -> Path:
    try:
        return scope.resolve_read(path)
    except FileAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/sessions/{session_id}/fs/tree")
async def fs_tree(path: str = ".", scope: PathScope = Depends(_scope)) -> list[dict]:
    """List the visible immediate children of a directory."""
    if not _resolve(scope, path).is_dir():
        raise HTTPException(status_code=404, detail="Directory not found")
    result = []
    for child in scope.entries(path):
        stat = child.stat()
        address = child.name if path == "." else f"{path.rstrip('/')}/{child.name}"
        entry = {
            "name": child.name,
            "path": address,
            "type": "dir" if child.is_dir() else "file",
            "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        }
        if child.is_file():
            entry["size"] = stat.st_size
        result.append(entry)
    return result


@router.get("/sessions/{session_id}/fs/file")
async def fs_file(
    path: str,
    scope: PathScope = Depends(_scope),
) -> dict:
    """Read a UTF-8 project file or shared resource."""
    target = _resolve(scope, path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    size = target.stat().st_size
    if size > _MAX_DEV_FILE_BYTES:
        raise HTTPException(status_code=413, detail="File too large")

    raw = target.read_bytes()
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=415, detail="Binary or non-UTF-8 file") from None

    stat = target.stat()
    return {
        "path": path.replace("\\", "/"),
        "content": content,
        "size": size,
        "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(),
    }


@router.get("/sessions/{session_id}/fs/download")
async def fs_download(
    path: str,
    scope: PathScope = Depends(_scope),
) -> FileResponse:
    """Stream a project file or shared resource."""
    target = _resolve(scope, path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path=target, filename=target.name)
