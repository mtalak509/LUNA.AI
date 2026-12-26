"""
`delegate_to_subagent` — единственный путь Main → Subagent.

Принцип П1: маршрут к субагенту возникает как tool call MainAgent, без супервайзора/графа-
оркестратора. Субагент — та же `BaseAgent` с холодной конфигурацией (П2), запускается как
`asyncio`-задача внутри процесса MainAgent (не отдельный ОС-процесс). Обработчик тула:
создаёт зону субагента, запускает субагента, мультиплексирует
его события в стрим MainAgent через `get_stream_writer()` и собирает контракт
`{summary, artifacts}` (subagent-output-contract: чистый advisor, никаких машинных патчей).

Краш субагента изолирован: исключение → штатный failed `tool_result`, петля MainAgent не падает.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

from langchain_core.tools import ToolException
from langgraph.config import get_stream_writer

from core.agent.runtime import get_runtime
from core.agent.tools import agent_tool
from core.agent.tools._subagents import get_subagent_factory
from core.agent.tools.fs_paths import session_directory

_logger = logging.getLogger(__name__)

_ZONE_SUBDIRS = ("notes", "artifacts", ".runtime")
_ARTIFACTS_DIR = "artifacts"


class DelegationError(ToolException):
    """Ошибка делегирования (напр. неизвестный тип субагента) — отдаётся модели для
    self-correction. ToolErrorMiddleware превратит её в ToolMessage(status="error")."""


def _writer() -> Callable[[dict], Any] | None:
    """Стрим-writer custom-канала или None (вне графа get_stream_writer кинет RuntimeError).

    События субагента эмитятся best-effort: сбой стрима не должен ронять делегацию.
    """
    try:
        return get_stream_writer()
    except Exception:  # noqa: BLE001 — нет графа/писателя → событий просто не будет
        return None


def _emit(writer: Callable[[dict], Any] | None, payload: dict) -> None:
    """Эмитнуть событие в custom-канал MainAgent, не роняя обработчик при сбое стрима."""
    if writer is None:
        return
    try:
        writer(payload)
    except Exception:  # noqa: BLE001
        _logger.debug("subagent event emit skipped", exc_info=True)


def _list_artifacts(zone: Path, session_root: Path) -> list[str]:
    """Publish readable artifact addresses from this delegation."""
    artifacts_dir = session_directory(session_root, f"subagents/{zone.name}/{_ARTIFACTS_DIR}")
    if not artifacts_dir.is_dir():
        return []
    return sorted(
        "luna://" + p.relative_to(session_root).as_posix()
        for p in artifacts_dir.rglob("*")
        if p.is_file() and p.resolve().is_relative_to(artifacts_dir)
    )


@agent_tool(is_write=False, main_only=True)
async def delegate_to_subagent(
    subagent_type: str,
    task_text: str,
    task_id: str | None = None,
) -> dict:
    """Delegate a self-contained task to a specialist listed in your prompt.

    Args:
        subagent_type: Specialist type.
        task_text: Complete assignment, including the allowed scope of changes.
        task_id: Optional plan item identifier.

    Returns a summary and artifact addresses in `{"summary": ..., "artifacts": [...]}`.
    """
    factory = get_subagent_factory()
    ctx = get_runtime().context

    session_root = ctx.session_root
    subagents_root = session_directory(session_root, "subagents")

    # Validate the type before creating its working directory.
    if not factory.resolve_agent_md(subagent_type).is_file():
        raise DelegationError(
            f"неизвестный тип субагента: {subagent_type!r}. "
            "Доступные типы перечислены в твоём промпте."
        )

    # 2. uid / namespace.
    uid = uuid4().hex
    uid6 = uid[:6]
    namespace = f"subagent.{subagent_type}.{uid6}"

    # Subagent RW zone: notes/ is scratch, artifacts/ holds deliverables.
    zone = subagents_root / uid
    for subdir in _ZONE_SUBDIRS:
        (zone / subdir).mkdir(parents=True, exist_ok=True)

    writer = _writer()
    _emit(
        writer,
        {
            "type": "namespace_open",
            "namespace": namespace,
            "subagent_type": subagent_type,
            "task_id": task_id,
        },
    )
    error_text: str | None = None
    try:
        # Build the subagent; the zone is an argument because the factory stores no session paths.
        sub = factory.build(
            subagent_type=subagent_type,
            uid=uid,
            workspace_path=ctx.workspace_path,
            session_root=session_root,
            zone=zone,
            shell_manager=ctx.shell_manager,
        )
        _logger.debug(f"Launched subagent: {namespace}")
        # Inherit the parent's permission/decision modes for every tool. HITL requests
        # use the same session ID and the existing session confirmation surface.
        async for ev in sub.run_stream(
            task_text,
            permission_mode=ctx.permission_mode,
            decision_mode=ctx.decision_mode,
            session_id=ctx.session_id,
        ):
            _emit(
                writer,
                {
                    "type": "subagent_event",
                    "namespace": namespace,
                    "mode": ev.mode,
                    "data": ev.data,
                    "task_id": task_id,
                },
            )

        # Contract: summary is the subagent's final message; artifacts come from the filesystem.
        artifacts = _list_artifacts(zone, session_root)
        return {"summary": sub.final_text, "artifacts": artifacts}

    except Exception as e:  # noqa: BLE001 — a subagent crash must not fail the MainAgent turn
        _logger.warning("subagent %s failed", namespace, exc_info=True)
        error_text = str(e)
        return {
            "summary": f"субагент завершился с ошибкой: {error_text}",
            "artifacts": [],
            "error": error_text,
        }
    finally:
        _emit(
            writer,
            {
                "type": "namespace_close",
                "namespace": namespace,
                "task_id": task_id,
                "error": error_text,
            },
        )
