"""AgentSession streams turn events. SessionManager owns the process session registry."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.agent.base import StreamEvent
from core.agent.bootstrap import SessionAgent
from core.agent.catalog import Catalog, CatalogEntry
from core.agent.messages import MessageStore
from core.agent.ownership import Lease, Ownership, SessionBusy
from core.agent.shell.shell_manager import ShellManager
from core.agent.tools._hitl import get_hitl_registry
from core.config import ModelBinding

_logger = logging.getLogger(__name__)


class AgentSession:
    """Обвязка вокруг MainAgent: один активный ход как Task + очередь событий сессии."""

    def __init__(
        self,
        agent: SessionAgent | None,
        *,
        session_id: str,
        profile: str,
        permission_mode: str,
        decision_mode: str,
    ) -> None:

        self._owner: SessionManager | None = None
        self._binding: str | None = None
        self._lease: Lease | None = None
        self._agent = agent
        self.profile = profile
        self.session_id = session_id
        self._permission_mode = permission_mode
        self._decision_mode = decision_mode
        self._queue: asyncio.Queue[StreamEvent] = asyncio.Queue()
        self._turn_task: asyncio.Task[None] | None = None
        self._last_activity: datetime = datetime.now(UTC)
        self._turn_counter = 0
        self._closing = False
        self._closed = False
        self._close_task: asyncio.Task[None] | None = None

    @property
    def permission_mode(self) -> str:
        return self._permission_mode

    @permission_mode.setter
    def permission_mode(self, mode: str) -> None:
        self.set_modes(permission_mode=mode)

    @property
    def decision_mode(self) -> str:
        return self._decision_mode

    @decision_mode.setter
    def decision_mode(self, mode: str) -> None:
        self.set_modes(decision_mode=mode)

    def _read_modes(self, record: CatalogEntry) -> None:
        self._permission_mode = record.permission_mode
        self._decision_mode = record.decision_mode

    def refresh_modes(self) -> None:
        if self._owner is not None:
            self._read_modes(self._owner.catalog.read(self.session_id))

    def set_modes(
        self, *, permission_mode: str | None = None, decision_mode: str | None = None
    ) -> None:
        """Atomically save explicit changes for the next turn, preserving its other mode."""
        if permission_mode is not None and permission_mode not in {"plan", "act"}:
            raise ValueError("Unknown permission mode")
        if decision_mode is not None and decision_mode not in {"confirm", "accept_all"}:
            raise ValueError("Unknown decision mode")
        if self._owner is None:
            self._permission_mode = permission_mode or self._permission_mode
            self._decision_mode = decision_mode or self._decision_mode
            return
        guard = nullcontext() if self._lease is not None else self._owner.mutation(self.session_id)
        with guard:
            catalog = self._owner.catalog
            record = catalog.read(self.session_id)
            changed = {
                key: value
                for key, value in (
                    ("permission_mode", permission_mode),
                    ("decision_mode", decision_mode),
                )
                if value is not None and value != getattr(record, key)
            }
            self._read_modes(catalog.update(record, **changed) if changed else record)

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
        self._last_activity = datetime.now(UTC)

    def run_turn(self, text: str) -> str:
        """Запустить ход как фоновый Task; НЕ блокирует. Возвращает turn_id.

        Один активный ход на сессию (история агента — общая мутируемая копия, конкурентные
        ходы её бы гонкой испортили). Вывод хода — через `events()`; ход может припарковаться
        на HITL, который резолвится отдельным `resolve_hitl` (потому не ждём завершения тут).
        """
        if self._closing:
            raise SessionBusy("Session is closing")
        if self.is_busy:
            raise SessionBusy("Another turn is already running")
        self._turn_counter += 1
        turn_id = f"turn-{self._turn_counter}"
        if self._owner:
            turn_id = self._owner.admit(self)
        try:
            assert self._agent is not None
            stream = self._agent.run_stream(
                text,
                permission_mode=self.permission_mode,
                decision_mode=self.decision_mode,
                session_id=self.session_id,
            )
            self._turn_task = asyncio.create_task(self._pump(turn_id, stream))
        except BaseException:
            self._finish(turn_id, "failed")
            raise
        self._turn_task.add_done_callback(lambda task: self._cancel_before_start(task, turn_id))
        return turn_id

    def _finish(self, turn_id: str, status: str) -> None:
        if self._lease is not None:
            try:
                assert self._owner is not None
                catalog = self._owner.catalog
                record = catalog.read(self.session_id)
                if status in ("failed", "cancelled"):
                    MessageStore(record.root).recover_tail()
                try:
                    catalog.update(record, turn_status=status)
                except OSError:
                    self._owner.ownership.remember_outcome(self.session_id, turn_id, status)
                    raise
            except Exception:
                _logger.exception("Unable to persist the final state of %s", turn_id)
                self._queue.put_nowait(
                    StreamEvent(
                        namespace="main",
                        mode="error",
                        data={"turn_id": turn_id, "error": "Unable to save the final turn state"},
                    )
                )
            finally:
                self._lease.close()
                self._lease = None

    def _cancel_before_start(self, task: asyncio.Task, turn_id: str) -> None:
        if task.cancelled():
            self._finish(turn_id, "cancelled")
            for kind in ("turn_cancelled", "turn_done"):
                self._queue.put_nowait(
                    StreamEvent("main", "control", {"type": kind, "turn_id": turn_id})
                )

    async def _pump(self, turn_id: str, stream: AsyncIterator[StreamEvent]) -> None:
        """Внутренний ход MainAgent: парсит вход, запускает LLM, эмитит события."""
        status = "completed"
        try:
            async for event in stream:
                if event.namespace == "main" and event.mode == "error":
                    status = "failed"
                self._queue.put_nowait(event)
                self._update_last_activity()
        except asyncio.CancelledError:
            status = "cancelled"
            _logger.info(f"Turn {turn_id} cancelled")
            self._queue.put_nowait(
                StreamEvent(
                    namespace="main",
                    mode="control",
                    data={
                        "type": "turn_cancelled",
                        "turn_id": turn_id,
                    },
                ),
            )
        except Exception as e:
            status = "failed"
            _logger.exception(f"Turn {turn_id} failed", exc_info=True)
            self._queue.put_nowait(
                StreamEvent(
                    namespace="main",
                    mode="error",
                    data={
                        "error": str(e),
                        "turn_id": turn_id,
                    },
                ),
            )
        finally:
            self._finish(turn_id, status)
            self._queue.put_nowait(
                StreamEvent(
                    namespace="main", mode="control", data={"type": "turn_done", "turn_id": turn_id}
                )
            )
            self._update_last_activity()

    def cancel_turn(self) -> bool:
        """Отменить активный ход. Вызывается извне.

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
        """Разрешить висящий HITL-вопрос ответом извне.

        Разблокирует припаркованный тул независимо от того, какой агент создал future
        (main или субагент — тот наследует session_id хода main). Реестр процессный,
        но записи скоупятся сессией (15.3): чужой/неизвестный id → HitlError.
        """
        get_hitl_registry().resolve(hitl_id, value, self.session_id)

    async def events(self) -> AsyncIterator[StreamEvent]:
        """Stream session events across turns, including each turn_done marker."""
        while True:
            ev = await self._queue.get()
            yield ev


# --- SessionManager ----------------------------------------------------------------------------


class SessionManager:
    """Durable session catalog and the runners owned by this process."""

    def __init__(
        self, root_path: Path, agent_factories: dict[str, Callable[..., SessionAgent]]
    ) -> None:
        self.catalog = Catalog(root_path)
        self.ownership = Ownership(self.catalog)
        self._agent_factories = agent_factories
        self._sessions: dict[str, AgentSession] = {}
        self._closing = False
        self._closed = False
        self._close_task: asyncio.Task[None] | None = None

    def create_session(
        self,
        profile: str,
        project: Path | None = None,
        *,
        permission_mode: str = "act",
        decision_mode: str = "confirm",
        model_binding: ModelBinding | None = None,
    ) -> tuple[str, AgentSession]:
        if self._closing:
            raise RuntimeError("Session manager is closing")
        if profile not in self._agent_factories:
            raise ValueError(f"Invalid profile: {profile}")
        record = self.catalog.create(
            profile,
            project,
            permission_mode=permission_mode,
            decision_mode=decision_mode,
            model_binding=model_binding,
        )
        with self.mutation(record.session_id):
            try:
                return record.session_id, self._open(record, activate=True)
            except BaseException:
                self.catalog.delete(record.session_id)
                raise

    def _open(self, record: CatalogEntry, *, activate: bool = False) -> AgentSession:
        existing = self._sessions.get(record.session_id)
        if existing is not None:
            return existing
        agent = self._build_agent(record) if activate else None
        session = AgentSession(
            agent,
            session_id=record.session_id,
            profile=record.profile,
            permission_mode=record.permission_mode,
            decision_mode=record.decision_mode,
        )
        session._owner = self
        session._binding = record.project
        self._wire_jobs(session)
        self._sessions[record.session_id] = session
        return session

    def _build_agent(self, record: CatalogEntry) -> SessionAgent:
        factory = self._agent_factories[record.profile]
        if record.project is None:
            return factory(record.root)
        return factory(record.root, workspace_path=self.catalog.validate_project(record.workspace))

    def _wire_jobs(self, session: AgentSession) -> None:
        manager = session.shell_manager
        if manager:
            manager.acquire_job_lease = lambda: self.ownership.jobs(session.session_id)

    def mutation(self, session_id: str) -> Lease:
        return self.ownership.acquire(session_id)

    @contextmanager
    def attachment_mutation(self, session_id: str) -> Iterator[None]:
        with self.mutation(session_id):
            record = self.ownership.recover(session_id)
            self._require_binding(record)
            yield
            self.catalog.update(record)

    @staticmethod
    def _require_binding(record: CatalogEntry) -> ModelBinding:
        if record.model_binding is None:
            raise ValueError("Legacy sessions are view-only. Start a new session with /reset.")
        return record.model_binding

    def admit(self, session: AgentSession) -> str:
        lease = self.mutation(session.session_id)
        try:
            record = self.ownership.recover(session.session_id)
            binding = self._require_binding(record)
            if record.project:
                self.catalog.validate_project(record.workspace)
            if session._agent is None or record.project != session._binding:
                session._agent = self._build_agent(record)
                session._binding = record.project
                self._wire_jobs(session)
            if isinstance(session._agent, SessionAgent):
                session._agent.model_binding = binding
            turn_id = f"turn-{record.revision + 1}"
            session._read_modes(record)
            self.catalog.update(record, turn_status="running", turn_id=turn_id)
            session._lease = lease
            return turn_id
        except BaseException:
            lease.close()
            raise

    def get_session(self, session_id: str) -> AgentSession | None:
        try:
            record = self.catalog.read(session_id)
        except KeyError:
            return None
        return self._open(record)

    def list_sessions(self, project: Path | None = None) -> list[dict[str, Any]]:
        return [
            dict(
                session_id=r.session_id,
                profile=r.profile,
                created_at=r.created_at,
                last_activity=r.last_activity,
                revision=r.revision,
                turn_status=r.turn_status,
                workspace_path=str(r.workspace),
                workspace_kind="external" if r.project else "managed",
                available=r.workspace.is_dir(),
                is_busy=r.turn_status == "running",
                permission_mode=r.permission_mode,
                decision_mode=r.decision_mode,
            )
            for snapshot in self.catalog.list(project)
            if (r := self._observable(snapshot.session_id))
        ]

    def _observable(self, session_id: str) -> CatalogEntry | None:
        try:
            return self.ownership.observe(session_id)
        except KeyError:
            return None

    async def rebind(self, session_id: str, path: Path) -> CatalogEntry:
        with self.mutation(session_id):
            self.ownership.require_idle_jobs(session_id)
            self.ownership.recover(session_id)
            return self.catalog.rebind(session_id, path)

    async def delete_session(self, session_id: str) -> None:
        with self.mutation(session_id):
            self.ownership.require_idle_jobs(session_id)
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
