"""Базовый класс агента с ReAct циклом."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, AgentState, InputAgentState
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.messages.utils import count_tokens_approximately
from langgraph.errors import GraphRecursionError
from openai import APIConnectionError

from core.agent.compaction import HistoryCompactor, Summarizer
from core.agent.messages import MessageStore
from core.agent.middleware import (
    ContextInjectMiddleware,
    DecisionMiddleware,
    PermissionMiddleware,
    ToolErrorMiddleware,
)
from core.agent.runtime import AgentRuntimeContext as AgentRuntimeContext
from core.agent.shell.shell_manager import ShellManager

_logger = logging.getLogger(__name__)

DEFAULT_RECURSION_LIMIT = 50

_SAFE_ERROR_CODES = frozenset(
    {
        "context_length_exceeded",
        "insufficient_quota",
        "invalid_api_key",
        "invalid_request_error",
        "invalid_type",
        "invalid_value",
        "missing_required_parameter",
        "model_not_found",
        "rate_limit_exceeded",
        "server_error",
        "unsupported_value",
    }
)


class _NamespaceLogAdapter(logging.LoggerAdapter):
    """Префиксует каждую запись namespace'ом агента.

    Main и субагенты живут в одном процессе и пишут в один лог; формат корневого
    логгера (core/app.py) namespace не содержит — вшиваем его в текст сообщения,
    чтобы строки разных агентов были различимы.
    """

    def process(self, msg: str, kwargs: Any) -> tuple[str, Any]:
        assert self.extra is not None
        return f"[{self.extra['namespace']}] {msg}", kwargs


_SUMMARY_PROMPT = (
    "Сожми диалог ниже в краткую сводку для продолжения работы: цель сессии, ключевые "
    "решения и их причины, затронутые артефакты/файлы, что осталось сделать. "
    "Ответь только сводкой, без вступлений."
)


@dataclass(frozen=True)
class AgentConfig:
    agent_md: str
    tool_pool: list
    namespace: str
    workspace_path: Path
    session_root: Path
    agent_scope: str
    is_subagent: bool = False
    response_format: Any = None
    subagent_path: Path | None = None
    shell_manager: ShellManager | None = None


def _strip_frontmatter(text: str) -> str:
    """Срезать YAML-frontmatter из agent.md (метаданные модели не нужны в system prompt).

    frontmatter (`---`…`---`) — машинные поля (name/description), в модель не уходят
    (конвенция формата промптов). Без frontmatter — текст возвращается как есть.
    """
    if text.startswith("---"):
        text = text.split("---", 2)[-1]
    return text.strip()


def load_agent_prompt(procedures_root: Path, rel_path: str) -> str:
    """Единый загрузчик промпта агента из процедурной памяти (срез frontmatter)."""
    return _strip_frontmatter((procedures_root / rel_path).read_text(encoding="utf-8"))


@dataclass
class StreamEvent:
    """Одно событие стрима наружу, помеченное namespace своего агента.
    Обертка над LangGraph Event, добавляющая namespace к astream
    """

    namespace: str
    mode: str  # "messages" | "updates" | "custom" — какой stream_mode породил
    data: Any


def _strip_reasoning(messages: list[BaseMessage]) -> list[BaseMessage]:
    """Убрать reasoning-блоки из `content` перед персистом и подачей в следующий ход.

    Reasoning эфемерен (принцип П3): не часть канона диалога и не нужен модели в
    следующих ходах — Responses API шлёт историю без серверного состояния, размышления
    прошлых витков не восстанавливаются и только жгут контекст. Наружу для UX reasoning
    по-прежнему стримится (mode='messages'/'updates' уже отданы), но в `messages.jsonl`
    и рабочую копию `self._messages` не попадает.

    Сообщения с reasoning копируются (`model_copy`) с очищенным content — остальные поля
    (tool_calls, usage_metadata, id, response_metadata) сохраняются; прочие проходят как есть.
    """
    cleaned: list[BaseMessage] = []
    for msg in messages:
        content = msg.content
        if isinstance(content, list):
            kept = [
                block
                for block in content
                if not (isinstance(block, dict) and block.get("type") == "reasoning")
            ]
            if len(kept) != len(content):
                msg = msg.model_copy(update={"content": kept})
        cleaned.append(msg)
    return cleaned


def _for_replay(message: BaseMessage) -> BaseMessage:
    """Replay full Responses items without references to discarded reasoning.

    Keep the LangGraph message ID and the call_id linking a tool to its result.
    Only the provider's item IDs belong to the original response.
    """
    if (
        not isinstance(message, AIMessage)
        or message.response_metadata.get("object") != "response"
        or not isinstance(message.content, list)
    ):
        return message
    content = message.content.copy()
    for index, block in enumerate(content):
        if not isinstance(block, dict):
            continue
        item_id = block.get("id")
        if not isinstance(item_id, str):
            continue
        if (block.get("type") in ("text", "output_text") and item_id.startswith("msg_")) or (
            block.get("type") == "function_call"
            and item_id.startswith("fc_")
            and block.get("call_id")
        ):
            content[index] = {key: value for key, value in block.items() if key != "id"}
    return message.model_copy(update={"content": content})


def _is_model_unavailable_error(exc: Exception) -> bool:
    """Распознать временную недоступность LLM backend по OpenAI-compatible ошибке."""
    return isinstance(exc, APIConnectionError) or getattr(exc, "status_code", None) == 404


class BaseAgent:
    """Run a graph with a turn-scoped model and persist only main-agent history."""

    def __init__(
        self,
        model: BaseChatModel,
        agent_config: AgentConfig,
    ) -> None:
        self.model = model
        self.agent_config = agent_config

        self._graph = create_agent(
            model=model,
            tools=agent_config.tool_pool,
            system_prompt=agent_config.agent_md,
            middleware=self._build_middleware(),
            context_schema=AgentRuntimeContext,
            response_format=agent_config.response_format,
        )

        self._log = _NamespaceLogAdapter(_logger, {"namespace": agent_config.namespace})

        self._store = None if agent_config.is_subagent else MessageStore(agent_config.session_root)
        self._messages = [_for_replay(m) for m in self._store.load()] if self._store else []
        # Компакция истории — только у MainAgent (субагент эфемерен).
        self._compactor = (
            None if self._store is None else HistoryCompactor(self._store, self._make_summarizer())
        )

        self._log.info(
            "agent ready: is_subagent=%s tools=%d history_loaded=%d",
            agent_config.is_subagent,
            len(agent_config.tool_pool),
            len(self._messages),
        )

    @property
    def final_text(self) -> str:
        """Текст последнего AIMessage рабочей копии — `summary` субагента для обработчика
        делегации.

        Инкапсулирует доступ к `self._messages`, чтобы `delegate_to_subagent` не лез в
        приватную копию. Сканируем с конца до первого AIMessage (финал хода — ответ модели).
        Пустая история / не-AIMessage финал → пустая строка.
        """
        for msg in reversed(self._messages):
            if isinstance(msg, AIMessage):
                return msg.text or ""
        return ""

    def _build_middleware(self) -> list[AgentMiddleware[AgentState, AgentRuntimeContext]]:
        """Построить middleware-стек для агента."""
        return [
            ToolErrorMiddleware(),
            PermissionMiddleware(),
            DecisionMiddleware(),
            ContextInjectMiddleware(),
        ]

    def _make_summarizer(self) -> Summarizer:
        """Фабрика summarizer для HistoryCompactor: один LLM-вызов → текст сводки."""

        async def summarize(messages: list[BaseMessage]) -> str:
            approx_tokens = count_tokens_approximately(messages)
            self._log.info(
                "summarizer start: msgs=%d ~tokens=%d",
                len(messages),
                approx_tokens,
            )
            rendered = "\n\n".join(f"{m.type}: {m.text}" for m in messages)
            try:
                resp = await self.model.ainvoke(
                    [SystemMessage(content=_SUMMARY_PROMPT), HumanMessage(content=rendered)]
                )
                summary = resp.text
            except Exception:
                raise RuntimeError("Cannot summarize history with the session model.") from None
            self._log.info(
                "summarizer done: summary_chars=%d",
                len(summary),
            )
            return summary

        return summarize

    async def run_stream(
        self,
        text: str,
        *,
        permission_mode: str,
        decision_mode: str,
        session_id: str,
        recursion_limit: int = DEFAULT_RECURSION_LIMIT,
    ) -> AsyncIterator[StreamEvent]:
        """Один ход агента стримом. Async-генератор событий своего namespace.

        Граф без checkpointer ничего не помнит между ходами → подаём ВСЮ рабочую копию
        self._messages каждый ход. Подлинно новые сообщения (из updates-веток model/tools)
        дописываем в копию и зеркалим в messages.jsonl. Токены (mode='messages') только
        отдаём наружу — это частичные чанки для UX, в историю их не пишем.
        """

        namespace = self.agent_config.namespace

        # 1. Контекст хода, конфигурируется на каждый ход.
        context = AgentRuntimeContext(
            permission_mode=permission_mode,
            decision_mode=decision_mode,
            namespace=namespace,
            workspace_path=self.agent_config.workspace_path,
            session_root=self.agent_config.session_root,
            agent_scope=self.agent_config.agent_scope,
            session_id=session_id,
            subagent_path=self.agent_config.subagent_path,
            shell_manager=self.agent_config.shell_manager,
        )

        # 2. Входное сообщение + рабочая копия + запись в журнал
        incoming: list[BaseMessage] = [HumanMessage(content=text)]
        self._messages.extend(incoming)
        if self._store:
            self._store.append(incoming)

        # 2a. Компакция, если история разрослась (сжать один раз, до подачи в граф).
        if self._compactor is not None:
            before_msgs = len(self._messages)
            self._messages = await self._compactor.maybe_compact(self._messages)
            if len(self._messages) != before_msgs:
                self._log.info(
                    "compacted: %d -> %d msgs, ~tokens=%d, summary persisted",
                    before_msgs,
                    len(self._messages),
                    count_tokens_approximately(self._messages),
                )

        # 3. Запуск графа
        self._log.info(
            "turn start: perm=%s decision=%s msgs=%d ~tokens=%d",
            permission_mode,
            decision_mode,
            len(self._messages),
            count_tokens_approximately(self._messages),
        )
        model_steps = 0  # витки ReAct = число завершений узла model
        tool_calls = 0  # суммарно tool_calls, запрошенных моделью за ход
        start_len = len(self._messages)
        try:
            async for mode, data in self._graph.astream(
                cast(InputAgentState, {"messages": self._messages}),
                context=context,
                stream_mode=["messages", "updates", "custom"],
                config={"recursion_limit": recursion_limit},
            ):
                yield StreamEvent(namespace=namespace, mode=mode, data=data)

                if mode == "updates":
                    if not isinstance(data, dict):
                        raise TypeError("Expected a mapping for graph updates")
                    for source, update in data.items():
                        if not (source in ("model", "tools") and update and update.get("messages")):
                            continue

                        # Счётчики + per-step DEBUG (только имена тулов).
                        if source == "model":
                            model_steps += 1
                            for m in update["messages"]:
                                for tc in getattr(m, "tool_calls", None) or []:
                                    tool_calls += 1
                                    self._log.debug("tool dispatched: %s", tc.get("name"))
                        else:  # tools
                            for m in update["messages"]:
                                ok = getattr(m, "status", None) != "error"
                                self._log.debug(
                                    "tool result: %s %s",
                                    getattr(m, "name", "?"),
                                    "ok" if ok else "err",
                                )

                        # Reasoning отдан наружу в yield выше, но в канон не персистится.
                        produced_messages = _strip_reasoning(update["messages"])
                        self._messages.extend(_for_replay(m) for m in produced_messages)
                        if self._store:
                            self._store.append(produced_messages)

            self._log.info(
                "turn done: new_msgs=%d steps=%d tool_calls=%d",
                len(self._messages) - start_len,
                model_steps,
                tool_calls,
            )

        except GraphRecursionError:
            self._log.error(
                "recursion limit exceeded: limit=%d steps=%d", recursion_limit, model_steps
            )
            yield StreamEvent(
                namespace=namespace,
                mode="error",
                data={"error": "recursion limit exceeded", "limit": recursion_limit},
            )
        except Exception as e:
            if _is_model_unavailable_error(e):
                self._log.warning("model unavailable")
                yield StreamEvent(
                    namespace=namespace,
                    mode="error",
                    data={
                        "code": "model_unavailable",
                        "error": (
                            "Модель недоступна. Восстановите подключение "
                            "или начните новую сессию."
                        ),
                    },
                )
                return

            # SDK messages and response bodies can include credentials or conversation text.
            status = getattr(e, "status_code", None)
            code = getattr(e, "code", None)
            param = getattr(e, "param", None)
            item = re.match(r"input\[\d{1,6}\]", param) if isinstance(param, str) else None
            self._log.error(
                "turn failed: exception=%s status=%s code=%s item=%s",
                type(e).__name__,
                status if type(status) is int and 100 <= status <= 599 else "-",
                code if isinstance(code, str) and code in _SAFE_ERROR_CODES else "-",
                item.group() if item else "-",
            )
            raise RuntimeError("Turn failed. Check the session model and connection.") from None
