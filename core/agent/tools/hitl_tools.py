"""
HITL-примитивы: ask_user / select_from_options.

Тонкие декларации поверх `request_human` (`_hitl.py`): тул упаковывает payload, хелпер
регистрирует future, эмитит событие и паркуется до ответа извне (`/hitl/respond` / REPL).
Оба — `is_write=False, main_only=False, fs_scope=None`: HITL инициирует любой агент.

"""

from __future__ import annotations

import logging

from langchain_core.tools import ToolException

from core.agent.runtime import get_runtime
from core.agent.tools import agent_tool
from core.agent.tools._hitl import request_human

_logger = logging.getLogger(__name__)
_MAX_OPTIONS = 10


class HitlToolsError(ToolException):
    """Ошибка HITL-примитивов.

    Обертка над ToolException: ToolErrorMiddleware превратит её в
    ToolMessage(status="error") → self-correction.
    """


@agent_tool(is_write=False, main_only=False, fs_scope=None)
async def ask_user(
    question: str,
    context_for_main: str | None = None,
    allow_main_dismissal: bool = True,
) -> dict:
    """Ask the user a free-form clarification question and wait for the answer.

    Use when information is missing, a decision is required or results are ambiguous.

    Args:
        question: A specific, self-contained question.
        context_for_main: Why you need the answer and what you will do next.
        allow_main_dismissal: Whether the question can be dismissed. Always True.

    Returns `{"value": <answer>, "source": "user"}`.
    """
    try:
        runtime_context = get_runtime().context
        answer = await request_human(
            kind="ask",
            payload={
                "question": question,
                "context_for_main": context_for_main,
                "allow_main_dismissal": allow_main_dismissal,
            },
            namespace=runtime_context.namespace,
            session_id=runtime_context.session_id,
            session_root=runtime_context.session_root,
            write_marker=(runtime_context.agent_scope == "main"),
        )
        return {"value": answer, "source": "user"}
    except Exception as e:
        raise HitlToolsError(f"Ошибка ask_user: {e}") from e


@agent_tool(is_write=False, main_only=False, fs_scope=None)
async def select_from_options(
    question: str,
    options: list[dict],
    source: str,
    allow_free_text: bool = True,
    allow_main_dismissal: bool = True,
) -> dict:
    """Ask the user to choose from options and wait for a decision.

    Use only options from previous tool results. Never invent options.

    Args:
        question: What the user is choosing and why.
        options: 1..10 objects with an id for subsequent tools, a user-facing label
            and optional metadata.
        source: Name of the tool that supplied the options (e.g. "find").
        allow_free_text: Allow a free-form answer alongside the options.
        allow_main_dismissal: Defaults to True. Always forwarded to the user.

    Returns `{"type": "selected", "id": ..., "source": ...}` or, when allowed,
    `{"type": "free_text", "value": ..., "source": ...}`.
    """
    if not options:
        raise HitlToolsError("select_from_options: options пуст — нужен хотя бы один вариант")
    if len(options) > _MAX_OPTIONS:
        raise HitlToolsError(
            f"select_from_options: слишком много вариантов ({len(options)} > {_MAX_OPTIONS});"
            "отфильтруй до наболее релевантных вариантов"
        )
    for option in options:
        if not (isinstance(option, dict) and "id" in option and "label" in option):
            raise HitlToolsError(
                "select_from_options: каждый вариант — объект с полями 'id' и 'label' "
                "(опционально 'metadata')"
            )

    runtime_context = get_runtime().context
    _logger.debug("select_from_options: source=%s options=%d", source, len(options))
    response = await request_human(
        kind="select",
        payload={
            "question": question,
            "options": options,
            "source": source,
            "allow_free_text": allow_free_text,
            "allow_main_dismissal": allow_main_dismissal,
        },
        namespace=runtime_context.namespace,
        session_id=runtime_context.session_id,
        session_root=runtime_context.session_root,
        write_marker=(runtime_context.agent_scope == "main"),
    )
    if not isinstance(response, dict):
        raise HitlToolsError(
            f"select_from_options: ожидался объект-ответ, получено {type(response).__name__}"
        )
    return {**response, "source": source}
