"""Жизненный цикл сессий + процессный /health."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response

from core.agent.session import SessionManager
from core.agent.tools._hitl import get_hitl_registry
from core.models import SessionCreateRequest, WorkspaceRebindRequest

from ._deps import get_session_manager

router = APIRouter()


@router.get("/health")
async def health_check(sessions: SessionManager = Depends(get_session_manager)) -> dict:
    """Процессная живость: суммарный pending_hitl по всем сессиям + счётчик сессий.

    Per-session факты (busy, режимы) — в GET /sessions.
    """
    try:
        pending = len(get_hitl_registry().pending_ids())
    except Exception:
        pending = 0
    return {
        "status": "ok",
        "pending_hitl": pending,
        "sessions_count": len(sessions.list_sessions()),
    }


@router.post("/sessions", status_code=201)
async def create_session(
    body: SessionCreateRequest, sessions: SessionManager = Depends(get_session_manager)
) -> dict:
    try:
        project = _backend_path(body.project) if body.project is not None else None
        session_id, _ = sessions.create_session(body.profile, project=project)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"session_id": session_id, "profile": body.profile}


@router.get("/sessions")
async def list_sessions(sessions: SessionManager = Depends(get_session_manager)) -> list[dict]:
    """Список сессий процесса: busy, режимы, метки активности."""
    return sessions.list_sessions()


def _backend_path(path: Path) -> Path:
    if not path.is_absolute():
        raise ValueError("Use an absolute project directory visible to the server")
    return path


@router.patch("/sessions/{session_id}/workspace")
async def rebind_workspace(
    session_id: str,
    body: WorkspaceRebindRequest,
    sessions: SessionManager = Depends(get_session_manager),
) -> dict:
    try:
        record = await sessions.rebind(session_id, _backend_path(body.path))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Unknown session_id") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "session_id": session_id,
        "workspace_path": str(record.workspace),
        "revision": record.revision,
    }


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(
    session_id: str, sessions: SessionManager = Depends(get_session_manager)
) -> Response:
    """Ручная чистка: гасит активный ход, удаляет сессию из реестра и с диска."""
    try:
        await sessions.delete_session(session_id)
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except KeyError as e:
        raise HTTPException(status_code=404, detail="Unknown session_id") from e
    return Response(status_code=204)
