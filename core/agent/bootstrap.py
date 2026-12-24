"""Build process resources and turn-scoped agent graphs for the CLI."""

from __future__ import annotations

import tempfile
from collections import deque
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from pathlib import Path

from langchain_core.language_models import BaseChatModel

from core.agent.base import AgentConfig, BaseAgent, StreamEvent
from core.agent.context_assembler import ContextAssembler
from core.agent.pool import FULL_POOL
from core.agent.shell.shell_manager import ShellManager
from core.agent.tools import assemble_pool
from core.agent.tools._hitl import HitlRegistry, set_hitl_registry
from core.agent.tools._subagents import (
    bind_subagent_factory,
)
from core.agent.tools._subagents import (
    from_model as subagent_factory_from_model,
)
from core.agent.tools.fs_paths import PathScope, validate_project_root
from core.config import InfraConfig, ModelBinding, load_settings
from core.providers.history import HistoryPolicy
from core.providers.registry import resolve

# Процедурная память репозитория — источник для дев-материализации (промпты main + субагентов).
_REPO_PROCEDURES = Path(__file__).parents[1] / "procedures"


def _materialize_procedures(root: Path) -> Path:
    """Refresh the bundled prompts without inheriting read-only installation modes."""
    procedures_root = root / "procedures"
    if not _REPO_PROCEDURES.is_dir():
        raise FileNotFoundError(_REPO_PROCEDURES)
    for source in _REPO_PROCEDURES.rglob("*"):
        if not source.is_file():
            continue
        target = procedures_root / source.relative_to(_REPO_PROCEDURES)
        target.parent.mkdir(parents=True, exist_ok=True)
        content = source.read_bytes()
        if target.is_file() and target.read_bytes() == content:
            continue
        # Other CLI processes may read the same prompt during startup.
        with tempfile.TemporaryDirectory(dir=target.parent) as staging:
            staged = Path(staging) / source.name
            staged.write_bytes(content)
            staged.replace(target)
    return procedures_root


def init_process(root: Path) -> Path:
    """Materialize prompts and initialize the process HITL registry."""
    procedures_root = _materialize_procedures(root)
    set_hitl_registry(HitlRegistry())
    return procedures_root


class SessionAgent:
    """Session resources persist while each turn builds a graph with current preferences."""

    def __init__(
        self,
        agent_config: AgentConfig,
        procedures_root: Path,
        config_home: Path,
        model_binding: ModelBinding | None,
        settings: InfraConfig | None = None,
        *,
        warnings: tuple[str, ...] = (),
    ) -> None:
        self.agent_config = agent_config
        self._pending_warnings = deque(warnings)
        self.model_binding = model_binding
        self.settings = settings
        self.config_home = config_home
        self.procedures_root = procedures_root

    def run_stream(
        self, text: str, *, permission_mode: str, decision_mode: str, session_id: str
    ) -> AsyncIterator[StreamEvent]:
        binding = self.model_binding
        if binding is None:
            raise ValueError("This session is view-only. Start a new session to continue.")
        cfg = self.settings or load_settings(self.config_home, binding=binding)
        provider = resolve(cfg, binding)
        try:
            model = provider.build_model(binding.model_id)
            history_policy = provider.history
        except Exception:
            raise ValueError("Cannot initialize the session model. Check setup.") from None
        return self._stream(
            cfg, model, history_policy, text, permission_mode, decision_mode, session_id
        )

    async def _stream(
        self,
        cfg: InfraConfig,
        model: BaseChatModel,
        history_policy: HistoryPolicy,
        text: str,
        permission_mode: str,
        decision_mode: str,
        session_id: str,
    ) -> AsyncIterator[StreamEvent]:
        while self._pending_warnings:
            message = self._pending_warnings.popleft()
            yield StreamEvent(
                namespace="main",
                mode="custom",
                data={"type": "project_memory_warning", "message": message},
            )

        tools = FULL_POOL
        if cfg.enabled_tools is not None:
            enabled = set(cfg.enabled_tools)
            if enabled.difference(tool.name for tool in tools):
                raise ValueError("Unknown tool name in config.toml enabled_tools")
            tools = [tool for tool in tools if tool.name in enabled]
        pool = assemble_pool(tools, agent_scope="main")
        agent = BaseAgent(model, replace(self.agent_config, tool_pool=pool), history_policy)
        factory = subagent_factory_from_model(model, tools, self.procedures_root, history_policy)
        with bind_subagent_factory(factory):
            async for event in agent.run_stream(
                text,
                permission_mode=permission_mode,
                decision_mode=decision_mode,
                session_id=session_id,
            ):
                yield event


def build_session_agent(
    session_root: Path,
    procedures_root: Path,
    *,
    workspace_path: Path | None = None,
    model_binding: ModelBinding | None = None,
    config_home: Path | None = None,
    settings: InfraConfig | None = None,
) -> SessionAgent:
    """Build the main agent with session storage independent of its working zone."""
    if workspace_path is None:
        workspace_path = session_root / "workspace"
        workspace_path.mkdir(parents=True, exist_ok=True)
    else:
        workspace_path = validate_project_root(workspace_path, config_home)
    scope = PathScope(
        agent_scope="main",
        workspace_path=workspace_path,
        session_root=session_root,
        home=config_home,
    )
    assembler = ContextAssembler(procedures_root, scope)
    agent_config = AgentConfig(
        context=assembler.assemble(),
        tool_pool=[],
        namespace="main",
        workspace_path=workspace_path,
        session_root=session_root,
        agent_scope="main",
        is_subagent=False,
        subagent_path=None,
        shell_manager=ShellManager(session_root),
    )
    return SessionAgent(
        agent_config,
        procedures_root,
        config_home or session_root.parent.parent,
        model_binding,
        settings,
        warnings=assembler.warnings,
    )


def build_agent_factory(procedures_root: Path) -> dict[str, Callable[[Path], SessionAgent]]:
    """Реестр фабрик агентов по профилям.

    Собирает фабрики агентов по профилю (Состав middleware, tools, начальное состояние workspace)
    """

    def _build(session_root: Path, *, workspace_path: Path | None = None) -> SessionAgent:
        return build_session_agent(session_root, procedures_root, workspace_path=workspace_path)

    return {"standalone": _build}
