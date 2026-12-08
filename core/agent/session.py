"""
Раннер `AgentSession` + реестр сессий `SessionManager` 

`AgentSession` — развязывает ход агента и потребителя событий. Ход MainAgent крутится
как `asyncio.Task` (`_pump`), события льются в `asyncio.Queue`;

`SessionManager` — тонкий владелец реестра сессий процесса и корня `/session/` на диске
(session = поддиректория `/session/<id>/`), БЕЗ HTTP: маршруты `/sessions/*` поверх него —
server.py.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from core.agent.catalog import Catalog, CatalogEntry
from core.agent.base import StreamEvent
from core.agent.bootstrap import SessionAgent
from core.agent.shell.shell_manager import ShellManager
from core.agent.tools._hitl import get_hitl_registry

_logger = logging.getLogger(__name__)


class AgentSession:
    """Обвязка вокруг MainAgent: один активный ход как Task + очередь событий сессии."""

    def __init__(
        self,
        agent: SessionAgent,
        *,
        session_id: str,
        profile: str,
        permission_mode: str,
        decision_mode: str,
        ) -> None:

        self._agent = agent
        self.profile = profile
        self.session_id = session_id
        self.permission_mode = permission_mode
        self.decision_mode = decision_mode
        self._queue: asyncio.Queue[StreamEvent] = asyncio.Queue()
        self._turn_task: asyncio.Task[None] | None = None
        self._last_activity: datetime = datetime.now(timezone.utc)
        self._turn_counter = 0
        self._closing = False
        self._closed = False
        self._close_task: asyncio.Task[None] | None = None

    @property
    def shell_manager(self) -> ShellManager | None:
        """The agent's session-owned manager; legacy runners may have none."""
        config = getattr(self._agent, "agent_config", None)
        return getattr(config, "shell_manager", None)

    @property
    def is_busy(self) -> bool:
        return self._turn_task is not None and not self._turn_task.done()

    @property
    def last_activity(self) -> str:
        return self._last_activity.isoformat()

    def _update_last_activity(self) -> None:
        self._last_activity = datetime.now(timezone.utc)

    def run_turn(self, text: str) -> str:
        """Запустить ход как фоновый Task; НЕ блокирует. Возвращает turn_id.

        Один активный ход на сессию (история агента — общая мутируемая копия, конкурентные
        ходы её бы гонкой испортили). Вывод хода — через `events()`; ход может припарковаться
        на HITL, который резолвится отдельным `resolve_hitl` (потому не ждём завершения тут).
        """
        if self._closing:
            raise RuntimeError("Session is closing")
        if self.is_busy:
            raise RuntimeError("Another turn is already running")
        self._turn_counter += 1
        turn_id = f"turn-{self._turn_counter}"
        self._turn_task = asyncio.create_task(self._pump(turn_id, text))
        return turn_id

    async def _pump(self, turn_id: str, text: str) -> None:
        """Внутренний ход MainAgent: парсит вход, запускает LLM, эмитит события."""
        try:
            async for event in self._agent.run_stream(
                text,
                permission_mode=self.permission_mode,
                decision_mode=self.decision_mode,
                session_id=self.session_id,
            ):
                self._queue.put_nowait(event)
                self._update_last_activity()
        except asyncio.CancelledError:
            _logger.info(f"Turn {turn_id} cancelled")
            self._queue.put_nowait(StreamEvent(
                namespace="main",
                mode="control",
                data={
                    "type": "turn_cancelled",
                    "turn_id": turn_id,
                }),
            )
        except Exception as e:
            _logger.exception(f"Turn {turn_id} failed", exc_info=True)
            self._queue.put_nowait(StreamEvent(
                namespace="main",
                mode="error",
                data={
                    "error": str(e),
                    "turn_id": turn_id,
                }),
            )
        finally:
            self._queue.put_nowait(
                  StreamEvent(namespace="main", mode="control", data={"type": "turn_done", "turn_id": turn_id})
              )
            self._update_last_activity()

    def cancel_turn(self) -> bool:
        """Отменить активный ход. Вызывается извне (HTTP `/sessions/{id}/cancel` / REPL).

        Отменяет Task хода: CancelledError всплывает через run_stream, отрабатывают все finally
        (HITL-future/маркер чистятся, граф закрывается), _pump эмитит turn_cancelled + turn_done.
        Гасит всё дерево хода разом, включая субагента.
        """
        if self._turn_task is None or self._turn_task.done():
            return False
        self._turn_task.cancel()
        self._update_last_activity()
        return True

    async def wait_turn(self) -> None:
        """Дождаться завершения хода."""
        if self._turn_task is not None and not self._turn_task.done():
            await asyncio.shield(asyncio.wait({self._turn_task}))

    async def close(self) -> None:
        """Finish the active turn and shell tasks, even if the caller is cancelled."""
        self._closing = True
        if self._closed:
            return
        if self._close_task is None or self._close_task.done():
            self._close_task = asyncio.create_task(self._close())
        try:
            await asyncio.shield(self._close_task)
        except asyncio.CancelledError:
            await asyncio.shield(self._close_task)
            raise

    async def _close(self) -> None:
        self.cancel_turn()
        try:
            await self.wait_turn()
        finally:
            manager = self.shell_manager
            if manager is not None:
                await manager.close()
        self._closed = True

    def resolve_hitl(self, hitl_id: str, value: Any) -> None:
        """Разрешить висящий HITL-вопрос ответом извне (HTTP `/hitl/respond` / REPL).

        Разблокирует припаркованный тул независимо от того, какой агент создал future
        (main или субагент — тот наследует session_id хода main). Реестр процессный,
        но записи скоупятся сессией (15.3): чужой/неизвестный id → HitlError.
        """
        get_hitl_registry().resolve(hitl_id, value, self.session_id)

    async def events(self) -> AsyncIterator[StreamEvent]:
        """Бесконечный async-генератор событий сессии (один SSE-стрим на весь сеанс).

        Не завершается на `turn_done` — тот отдаётся наружу как рядовое control-событие,
        маркирующее конец хода. `/events` открывается один раз и переживает много ходов.
        """
        while True:
            ev = await self._queue.get()
            yield ev


# --- SessionManager ----------------------------------------------------------------------------

class SessionManager:
    """Durable session catalog and the runners owned by this process."""

    def __init__(self, root_path: Path, agent_factories: dict[str, Callable[..., SessionAgent]]) -> None:
        self.catalog = Catalog(root_path)
        self._agent_factories = agent_factories
        self._sessions: dict[str, AgentSession] = {}
        self._closing = False
        self._closed = False
        self._close_task: asyncio.Task[None] | None = None

    def create_session(self, profile: str, project: Path | None = None) -> tuple[str, AgentSession]:
        if self._closing:
            raise RuntimeError("Session manager is closing")
        if profile not in self._agent_factories:
            raise ValueError(f"Invalid profile: {profile}")
        record = self.catalog.create(profile, project)
        return record.session_id, self._open(record)

    def _open(self, record: CatalogEntry) -> AgentSession:
        existing = self._sessions.get(record.session_id)
        if existing is not None:
            return existing
        factory = self._agent_factories[record.profile]
        agent = (factory(record.root) if record.project is None
                 else factory(record.root, workspace_path=self.catalog.validate_project(record.workspace)))
        session = AgentSession(agent, session_id=record.session_id, profile=record.profile,
                               permission_mode=record.permission_mode, decision_mode=record.decision_mode)
        self._sessions[record.session_id] = session
        return session

    def get_session(self, session_id: str) -> AgentSession | None:
        try:
            record = self.catalog.read(session_id)
        except KeyError:
            return None
        return self._open(record)

    def list_sessions(self, project: Path | None = None) -> list[dict[str, Any]]:
        return [
            dict(session_id=r.session_id, profile=r.profile, created_at=r.created_at,
                 last_activity=r.last_activity, revision=r.revision, turn_status=r.turn_status,
                 workspace_path=str(r.workspace), workspace_kind="external" if r.project else "managed",
                 available=r.workspace.is_dir(),
                 is_busy=bool((runner := self._sessions.get(r.session_id)) and runner.is_busy),
                 permission_mode=runner.permission_mode if runner else r.permission_mode,
                 decision_mode=runner.decision_mode if runner else r.decision_mode)
            for r in self.catalog.list(project)
        ]

    async def rebind(self, session_id: str, path: Path) -> CatalogEntry:
        record = self.catalog.rebind(session_id, path)
        session = self._sessions.pop(session_id, None)
        if session:
            await session.close()
        return record

    async def delete_session(self, session_id: str) -> None:
        self.catalog.read(session_id)
        session = self._sessions.get(session_id)
        if session:
            await session.close()
        self.catalog.delete(session_id)
        self._sessions.pop(session_id, None)

    async def close(self) -> None:
        """Close every session without removing its files; failed cleanup can retry."""
        self._closing = True
        if self._closed:
            return
        if self._close_task is None or self._close_task.done():
            self._close_task = asyncio.create_task(self._close_all())
        try:
            await asyncio.shield(self._close_task)
        except asyncio.CancelledError:
            await asyncio.shield(self._close_task)
            raise

    async def _close_all(self) -> None:
        sessions = tuple(self._sessions.values())
        results = await asyncio.gather(
            *(session.close() for session in sessions), return_exceptions=True
        )
        for result in results:
            if isinstance(result, BaseException):
                raise RuntimeError("Could not close all sessions") from result
        self._closed = True
