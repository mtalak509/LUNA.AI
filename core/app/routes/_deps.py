"""FastAPI dependencies for session-scoped routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import Depends, HTTPException, Request

from core.agent.catalog import CatalogEntry
from core.agent.session import AgentSession, SessionManager


def get_session_manager(request: Request) -> SessionManager:
    return request.app.state.sessions


async def get_session(session_id: str, request: Request) -> AgentSession:
    """Сессия по id из реестра; неизвестный id → 404 (id минтит только бэкенд)."""
    try:
        session = request.app.state.sessions.get_session(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown session_id")
    return session


def get_record(
    session_id: str, sessions: SessionManager = Depends(get_session_manager)
) -> CatalogEntry:
    """Read persisted state, including interrupted turns, without opening a runner."""
    try:
        return sessions.ownership.observe(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Unknown session_id") from exc


def session_paths(record: CatalogEntry = Depends(get_record)) -> tuple[Path, Path]:
    return record.workspace, record.root


def get_event_owner(
    session: AgentSession = Depends(get_session), record: CatalogEntry = Depends(get_record)
) -> AgentSession:
    if record.turn_status == "running" and not session.is_busy:
        raise HTTPException(status_code=409, detail="The active turn belongs to another process")
    return session
