"""Build process resources and turn-scoped agent graphs for the CLI and server."""

from __future__ import annotations

import shutil
import warnings
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Callable

from core.config import InfraConfig, get_config
from core.agent.base import AgentConfig, BaseAgent, StreamEvent, load_agent_prompt
from core.agent.pool import FULL_POOL
from core.agent.tools.fs_paths import validate_project_root
from core.agent.tools import assemble_pool
from core.agent.tools._clients import from_config, bind_clients
from core.agent.tools._subagents import (
    from_config as subagent_factory_from_config,
    bind_subagent_factory,
)
from core.agent.tools._hitl import HitlRegistry, set_hitl_registry
from core.agent.shell.shell_manager import ShellManager

# Процедурная память репозитория — источник для дев-материализации (промпты main + субагентов).
_REPO_PROCEDURES = Path(__file__).parents[1] / "procedures"
# Имя промпта MainAgent внутри procedures_root (субагенты — agents/<type>/agent.md).
_MAIN_PROMPT_REL = "main_agent.ru.md"


def _materialize_procedures(root: Path) -> Path:
    """Скопировать процедурную память репо в root/procedures (дев-шим).

    Делает процедурную память материализованным артефактом ПРОЦЕССА (15.1).
    Перезаписываем на каждый старт (dirs_exist_ok), чтобы правки
    промптов в репо подхватывались при перезапуске. Возвращает procedures_root, из которого
    затем одинаково собираются и MainAgent любой сессии, и субагенты. Имя `procedures`
    в корне сессий зарезервировано (коллизии с session_id нет — тот uuid4.hex).
    """
    procedures_root = root / "procedures"
    shutil.copytree(_REPO_PROCEDURES, procedures_root, dirs_exist_ok=True)
    return procedures_root


def init_process(root: Path) -> Path:
    """Materialize prompts and initialize the process HITL registry."""
    procedures_root = _materialize_procedures(root)
    set_hitl_registry(HitlRegistry())
    return procedures_root


class SessionAgent:
    """Session resources persist while each turn builds a graph with current preferences."""

    def __init__(self, agent_config: AgentConfig, procedures_root: Path) -> None:
        self.agent_config = agent_config
        self.procedures_root = procedures_root

    def run_stream(
        self, text: str, *, permission_mode: str, decision_mode: str, session_id: str
    ) -> AsyncIterator[StreamEvent]:
        return self._stream(get_config(), text, permission_mode, decision_mode, session_id)

    async def _stream(
        self, cfg: InfraConfig, text: str, permission_mode: str, decision_mode: str, session_id: str
    ) -> AsyncIterator[StreamEvent]:
        tools = FULL_POOL
        if cfg.enabled_tools is not None:
            enabled = set(cfg.enabled_tools)
            if enabled.difference(tool.name for tool in tools):
                raise ValueError("Unknown tool name in config.toml enabled_tools")
            tools = [tool for tool in tools if tool.name in enabled]
        pool = assemble_pool(tools, agent_scope="main", disabled_features=cfg.disabled_features)
        agent = BaseAgent(cfg, replace(self.agent_config, tool_pool=pool))
        factory = subagent_factory_from_config(cfg, tools, self.procedures_root)
        clients = from_config(cfg)
        try:
            with bind_clients(clients), bind_subagent_factory(factory):
                async for event in agent.run_stream(
                    text,
                    permission_mode=permission_mode,
                    decision_mode=decision_mode,
                    session_id=session_id,
                ):
                    yield event
        finally:
            if clients.rag is not None:
                await clients.rag.aclose()


def build_session_agent(
    session_root: Path, procedures_root: Path, *, workspace_path: Path | None = None
) -> SessionAgent:
    """Build the main agent with session storage independent of its working zone."""
    if workspace_path is None:
        workspace_path = session_root / "workspace"
        workspace_path.mkdir(parents=True, exist_ok=True)
    else:
        workspace_path = validate_project_root(workspace_path)
    agent_config = AgentConfig(
        agent_md=load_agent_prompt(procedures_root, _MAIN_PROMPT_REL),
        tool_pool=[],
        namespace="main",
        workspace_path=workspace_path,
        session_root=session_root,
        agent_scope="main",
        is_subagent=False,
        subagent_path=None,
        shell_manager=ShellManager(session_root),
    )
    return SessionAgent(agent_config, procedures_root)


def build_agent_factory(procedures_root: Path) -> dict[str, Callable[[Path], SessionAgent]]:
    """Реестр фабрик агентов по профилям.

    Собирает фабрики агентов по профилю (Состав middleware, tools, начальное состояние workspace)
    """

    def _build(session_root: Path, *, workspace_path: Path | None = None) -> SessionAgent:
        return build_session_agent(session_root, procedures_root, workspace_path=workspace_path)

    return {"standalone": _build}


def build_agent(session_root: Path) -> SessionAgent:
    """DEPRECATED: используйте `init_process()` + `build_session_agent()`.

    Переходный шим односессионного режима: корень процесса = корень единственной сессии,
    init + build одним вызовом. Все входы переведены (прод — server.py/SessionManager в 15.4,
    дев — REPL/devfront в 15.5); оставлен только для обратной совместимости внешних скриптов.
    """
    warnings.warn(
        "build_agent() устарел: используйте init_process() + build_session_agent()",
        DeprecationWarning,
        stacklevel=2,
    )
    procedures_root = init_process(session_root)
    return build_session_agent(session_root, procedures_root)
