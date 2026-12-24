"""Build delegated agents using the settings and tools of their parent turn."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool, ToolException

from core.agent.base import AgentConfig, BaseAgent
from core.agent.context_assembler import AgentContext
from core.agent.procedures import load_agent_prompt
from core.agent.shell.shell_manager import ShellManager
from core.agent.tools import assemble_pool
from core.providers.history import HistoryPolicy


def _agent_md_rel(subagent_type: str) -> str:
    """Относительный путь к промпту субагента в процедурной памяти."""
    return f"agents/{subagent_type}/agent.md"


@dataclass(frozen=True)
class SubagentFactory:
    """Build a subagent instance (`BaseAgent`) from process infrastructure.

    `build()` lives on the factory rather than the tool: the thin
    `delegate_to_subagent` calls `factory.build(...)`, and the factory
    encapsulates reading `agent.md` + `assemble_pool` + assembling
    `AgentConfig`. Tests replace the holder with a stub.
    """

    model: BaseChatModel
    full_pool: list[BaseTool]  # shared pool; assemble_pool(subagent) subtracts from it
    procedures_root: Path  # .../procedures/  → agents/<type>/agent.md
    history_policy: HistoryPolicy

    def resolve_agent_md(self, subagent_type: str) -> Path:
        """Путь к `agent.md` специализации. Существование проверяет вызывающий (6.2)."""
        return self.procedures_root / _agent_md_rel(subagent_type)

    def build(
        self,
        *,
        subagent_type: str,
        uid: str,
        workspace_path: Path,
        session_root: Path,
        zone: Path,
        shell_manager: ShellManager | None = None,
    ) -> BaseAgent:
        """Build a subagent for `subagent_type`/`uid`.

        `workspace_path` is the MainAgent session workspace (the subagent sees
        it read-only through `PathScope`); `zone` is the subagent RW zone
        (`<session_root>/subagents/<uid>/`), passed by the caller — the factory
        does not store session paths (15.2). The pool is the shared pool minus
        `main_only` (`assemble_pool(scope="subagent")`). Missing `agent.md`
        raises `FileNotFoundError` (handler 6.2 converts it to `DelegationError`
        — self-correctable "unknown type").
        """
        agent_md = load_agent_prompt(self.procedures_root, _agent_md_rel(subagent_type))
        agent_config = AgentConfig(
            context=AgentContext(agent_md),
            tool_pool=assemble_pool(
                self.full_pool,
                agent_scope="subagent",
            ),
            namespace=f"subagent.{subagent_type}.{uid[:6]}",
            workspace_path=workspace_path,
            session_root=session_root,
            agent_scope="subagent",
            is_subagent=True,
            subagent_path=zone,
            shell_manager=shell_manager,
        )
        return BaseAgent(self.model, agent_config, self.history_policy)


_factory: ContextVar[SubagentFactory | None] = ContextVar("subagent_factory", default=None)


def set_subagent_factory(value: SubagentFactory) -> None:
    """Bind an explicit dependency in the current execution context."""
    _factory.set(value)


@contextmanager
def bind_subagent_factory(value: SubagentFactory) -> Iterator[None]:
    token = _factory.set(value)
    try:
        yield
    finally:
        _factory.reset(token)


def get_subagent_factory() -> SubagentFactory:
    value = _factory.get()
    if value is None:
        raise ToolException(
            "Фабрика субагентов не инициализирована: "
            "set_subagent_factory(...) не был вызван на старте процесса"
        )
    return value


def from_model(
    model: BaseChatModel,
    tools: list[BaseTool],
    procedures_root: Path,
    history_policy: HistoryPolicy,
) -> SubagentFactory:
    """Build a `SubagentFactory` from ready-made parts.

    `procedures_root` is the process-wide materialized procedural memory,
    from which the MainAgent prompt is also loaded (`build_session_agent`) —
    main and subagents are assembled from the same folder. Materialization
    is done by the entry point: a copy of the repo (`init_process`).
    """
    return SubagentFactory(
        model=model,
        history_policy=history_policy,
        full_pool=tools,
        procedures_root=procedures_root,
    )
