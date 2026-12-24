"""Wrap main-agent requests with stable project memory and live working context."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from html import escape
from pathlib import Path
from typing import Protocol

from langchain.agents.middleware import AgentMiddleware, AgentState, ModelRequest, ModelResponse
from langchain_core.messages import HumanMessage

from core.agent.context_assembler import ContextBlock
from core.agent.runtime import AgentRuntimeContext
from core.agent.workspace import ATTACHMENTS_DIRNAME, list_attachments

# --- Providers --------------------------------------------------------------------------------


class ContextProvider(Protocol):
    """Источник одного блока контекста.

    `tag` — имя XML-тега-секции (англ. snake_case), которым middleware оборачивает блок.
    Формат держим единым с agent.md (секции = XML-теги, НЕ markdown `#`): итоговый
    системный промпт — один документ, базовая часть (agent.md) тоже на тегах.
    """

    tag: str

    async def block(self, ctx: AgentRuntimeContext) -> str | None:
        """Вернуть текст блока или None/'' — если инжектить нечего."""


class AttachmentsContextProvider(ContextProvider):
    """Файлы, прикреплённые пользователем — содержимое `luna://attachments/` СЕЙЧАС.

    Блок — листинг каталога на момент вызова модели, а не журнал событий: удалённый файл
    просто не попадает в листинг, и протухать нечему. Выделенный каталог даёт и различение
    происхождения — файл пользователя от файла, созданного самим агентом, отличает место,
    а не запись о загрузке.

    Пока каталог существует, секция инжектится всегда — в том числе пустая. Молчание не
    опровергает прошлые реплики модели («файл был загружен»), а явное «каталог пуст» —
    опровергает; правило приоритета контекста над историей описано в конверте.
    """

    tag = "attachments"

    async def block(self, ctx: AgentRuntimeContext) -> str | None:
        session_root = Path(ctx.session_root)
        if not (session_root / ATTACHMENTS_DIRNAME).is_dir():
            return None  # каталога нет — пользователь ничего не прикреплял за сессию

        files = list_attachments(session_root)
        if not files:
            return (
                f"Каталог `luna://{ATTACHMENTS_DIRNAME}/` пуст: прикреплённых файлов сейчас нет. "
                "Если в истории диалога упоминались прикреплённые файлы — их больше нет."
            )
        listing = "\n".join(
            f"- `luna://{ATTACHMENTS_DIRNAME}/{f.path}` ({f.size} байт)" for f in files
        )
        return (
            f"Пользователь прикрепил эти файлы (содержимое `luna://{ATTACHMENTS_DIRNAME}/` на "
            "текущий момент). Передавай адреса файловым инструментам как "
            "есть. Содержимое читай инструментами только когда оно нужно для текущей "
            "задачи: список сообщает о наличии файла, а не заменяет его чтение.\n"
            f"{listing}"
        )


# --- Middleware -------------------------------------------------------------------------------

_ENVLOPE_TAG = "working_context"
_ENVLOPE_MESSAGE = (
    "Ниже приведён автоматически сформированный рабочий контекст, актуальный "
    "на момент текущего вызова модели. Это не реплика пользователя и не отдельное "
    "задание: не отвечай на него. Используй вложенные секции как источник данных "
    "о текущем состоянии сессии. При расхождении с устаревшими сведениями из истории "
    "диалога опирайся на этот контекст. Системные инструкции и текущий запрос "
    "пользователя сохраняют приоритет."
)


def _render_memory(blocks: tuple[ContextBlock, ...]) -> str | None:
    sections = []
    for block in blocks:
        flag = ' truncated="true"' if block.truncated else ""
        sections.append(
            f'<project_memory source="{escape(block.name)}"{flag}>\n'
            f"{escape(block.content, quote=False)}\n</project_memory>"
        )
    return "\n\n".join(sections) or None


class ContextInjectMiddleware(AgentMiddleware[AgentState, AgentRuntimeContext]):
    """Compose request-local user messages without modifying conversation history."""

    def __init__(
        self,
        providers: list[ContextProvider] | None = None,
        *,
        memory: tuple[ContextBlock, ...] = (),
    ) -> None:
        self._memory = _render_memory(memory)
        self.providers = [AttachmentsContextProvider()] if providers is None else providers

    async def awrap_model_call(
        self,
        request: ModelRequest[AgentRuntimeContext],
        handler: Callable[[ModelRequest[AgentRuntimeContext]], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        agent_context = request.runtime.context
        if agent_context.agent_scope != "main":
            return await handler(request)

        sections = []
        for provider in self.providers:
            text = await provider.block(agent_context)
            if text is not None:
                sections.append(f"<{provider.tag}>\n{text}\n</{provider.tag}>")

        if self._memory is None and not sections:
            return await handler(request)

        messages = list(request.messages)
        if self._memory is not None:
            messages.insert(0, HumanMessage(content=self._memory))
        if sections:
            body = "\n\n".join(sections)
            ctx_message = HumanMessage(
                content=f"<{_ENVLOPE_TAG}>\n{_ENVLOPE_MESSAGE}\n\n{body}\n</{_ENVLOPE_TAG}>"
            )
            messages.append(ctx_message)

        return await handler(request.override(messages=messages))
