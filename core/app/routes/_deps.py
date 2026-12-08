"""FastAPI dependencies for session-scoped routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import Depends, HTTPException, Request

from core.agent.session import AgentSession, SessionManager


def get_session_manager(request: Request) -> SessionManager:
    return request.app.state.sessions


def get_session(session_id: str, request: Request) -> AgentSession:
    """Сессия по id из реестра; неизвестный id → 404 (id минтит только бэкенд)."""
    session = request.app.state.sessions.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown session_id")
    return session


def session_paths(
    session_id: str,
    request: Request,
    _session: AgentSession = Depends(get_session),
) -> tuple[Path, Path]:
    """Return trusted workspace and storage locations only after validating the session in the registry."""
    session_root = request.app.state.session_root / session_id
    return session_root / "workspace", session_root
