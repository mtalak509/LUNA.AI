"""Shared context for one turn in LangChain middleware and tools."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from langgraph.runtime import Runtime
from langgraph.runtime import get_runtime as graph_runtime

from core.agent.shell.shell_manager import ShellManager


@dataclass
class AgentRuntimeContext:
    permission_mode: str
    decision_mode: str
    namespace: str
    workspace_path: Path
    session_root: Path
    agent_scope: str
    session_id: str
    subagent_path: Path | None = None
    shell_manager: ShellManager | None = None


def get_runtime() -> Runtime[AgentRuntimeContext]:
    return graph_runtime(AgentRuntimeContext)
