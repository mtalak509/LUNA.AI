"""HTTP access to saved history and conversation-owned attachments."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse

from core.agent.catalog import CatalogEntry
from core.agent.messages import MessageStore
from core.agent.ownership import SessionBusy
from core.agent.session import SessionManager
from core.agent.tools.fs_paths import FileAccessError
from core.agent.workspace import (
    MAX_UPLOAD_BYTES,
    FileConflictError,
    FileMissingError,
    FileTooLargeError,
    WorkspaceManager,
)

from ._deps import get_record, get_session_manager, session_paths

router = APIRouter()

# --- Session history ---


@router.get("/sessions/{session_id}/history")
async def get_history(record: CatalogEntry = Depends(get_record)) -> dict:
    """Return saved messages and the revision clients can compare after polling."""
    return {
        **MessageStore(record.root).load_ui_messages(),
        "revision": record.revision,
        "turn_status": record.turn_status,
        "is_busy": record.turn_status == "running",
        "workspace_path": str(record.workspace),
        "available": record.workspace.is_dir(),
    }


# --- Attachments ---


def get_workspace(paths: tuple[Path, Path] = Depends(session_paths)) -> WorkspaceManager:
    """Manager for the session's zone. Depends on `session_paths`: registry first, path after."""
    return WorkspaceManager(workspace_path=paths[0], session_root=paths[1])


@contextmanager
def _as_http_error() -> Iterator[None]:
    """Translate the manager's error taxonomy into status codes."""
    try:
        yield
    except KeyError as e:
        raise HTTPException(status_code=404, detail="Unknown session_id") from e
    except SessionBusy as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except FileAccessError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except FileConflictError as e:
        raise HTTPException(status_code=409, detail=f"{e} (use ?overwrite=true)") from e
    except FileTooLargeError as e:
        raise HTTPException(status_code=413, detail=str(e)) from e
    except FileMissingError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/sessions/{session_id}/attachments", status_code=201)
async def upload_attachment(
    session_id: str,
    file: UploadFile,
    path: str | None = None,
    overwrite: bool = False,
    sessions: SessionManager = Depends(get_session_manager),
    workspace: WorkspaceManager = Depends(get_workspace),
) -> dict:
    """Attach a file to the session. `path` is relative to `attachments/`."""

    # read(cap + 1): never buffer beyond the cap — an oversized body is detected by length.
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    with _as_http_error(), sessions.attachment_mutation(session_id):
        saved = workspace.attach(path or file.filename or "", content, overwrite=overwrite)
    return {"path": saved.path, "size": saved.size}


@router.get("/sessions/{session_id}/attachments")
async def list_attachments(workspace: WorkspaceManager = Depends(get_workspace)) -> dict:
    """Flat listing of `attachments/` — the same set the agent sees in its context."""
    return {
        "files": [
            {
                "path": f.path,
                "uri": f"luna://attachments/{f.path}",
                "size": f.size,
                "mtime": f.mtime.isoformat(),
            }
            for f in workspace.list_attachments()
        ]
    }


@router.get("/sessions/{session_id}/attachments/{path:path}")
async def get_attachment(
    path: str,
    workspace: WorkspaceManager = Depends(get_workspace),
) -> FileResponse:
    """Download one attachment."""
    with _as_http_error():
        target = workspace.open_attachment(path)
    return FileResponse(path=target, filename=target.name)


@router.delete("/sessions/{session_id}/attachments/{path:path}")
async def delete_attachment(
    session_id: str,
    path: str,
    sessions: SessionManager = Depends(get_session_manager),
    workspace: WorkspaceManager = Depends(get_workspace),
) -> dict:
    """Delete one attachment. It leaves the agent's context on the next model call."""
    with _as_http_error(), sessions.attachment_mutation(session_id):
        workspace.delete_attachment(path)
    return {"deleted": path}
