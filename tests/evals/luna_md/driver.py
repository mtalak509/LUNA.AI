"""Sequential memory scenarios on one session and one event loop."""

import json
from collections.abc import Awaitable, Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self
from unittest.mock import patch

from deepeval.test_case import ToolCall
from langchain.agents.middleware import ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage, messages_to_dict

from core.agent import base
from core.agent.bootstrap import SessionAgent, build_session_agent, init_process
from core.agent.compaction import HistoryCompactor, Summarizer
from core.agent.messages import MessageStore
from core.agent.middleware import ContextInjectMiddleware
from core.agent.runtime import AgentRuntimeContext
from core.agent.session import AgentSession
from core.config import require_default
from tests.evals.config import eval_settings
from tests.evals.harness import ScenarioRun, ScenarioRunner, _final_text, _tool_calls


@dataclass
class MemoryTurn(ScenarioRun):
    checks: list[ToolCall]


def _successful_checks(messages: list[BaseMessage]) -> list[ToolCall]:
    """Only results available before the model requested a mutation, excluding its whole batch."""
    prior = []
    for message in messages:
        if isinstance(message, AIMessage) and any(
            call["name"] in {"edit", "write", "rm"} for call in message.tool_calls
        ):
            break
        if not isinstance(message, ToolMessage) or message.status == "success":
            prior.append(message)
    return [call for call in _tool_calls(prior) if call.output is not None]


@dataclass
class MemoryDriver:
    session: AgentSession
    session_root: Path
    workspace: Path
    artifacts: Path
    agents: list[SessionAgent] = field(default_factory=list, init=False)
    summaries: list[str] = field(default_factory=list, init=False)
    tails: list[list[BaseMessage]] = field(default_factory=list, init=False)
    prefixes: list[str] = field(default_factory=list, init=False)
    resolutions: list[bool] = field(default_factory=list, init=False)

    @classmethod
    def open(
        cls,
        root: Path,
        workspace: Path,
        *,
        session_id: str = "eval",
        decision_mode: str = "confirm",
    ) -> Self:
        """Open an existing fixture workspace. Reuse the session ID for a cold resume."""
        # Automated approvals must never grant host access, including via delegation.
        tools = [
            "read",
            "write",
            "edit",
            "ls",
            "find",
            "grep",
            "rm",
            "ask_user",
            "select_from_options",
        ]
        settings = eval_settings().agent_config().model_copy(update={"enabled_tools": tools})
        session_root = root / session_id
        agent = build_session_agent(
            session_root,
            init_process(root),
            workspace_path=workspace,
            model_binding=require_default(settings),
            settings=settings,
        )
        session = AgentSession(
            agent,
            session_id=session_id,
            profile="standalone",
            permission_mode="act",
            decision_mode=decision_mode,
        )
        return cls(session, session_root, workspace, root)

    async def close(self) -> None:
        await self.session.close()

    async def turn(self, text: str, *, approve: bool = False, compact: bool = False) -> MemoryTurn:
        store = MessageStore(self.session_root)
        store.load()
        before = store.message_count
        start = len(self.prefixes)
        decisions = len(self.resolutions)
        summaries = len(self.summaries)
        with ExitStack() as stack:
            stack.enter_context(
                patch.object(ContextInjectMiddleware, "awrap_model_call", self._observer())
            )
            if compact:
                stack.enter_context(patch.object(base, "HistoryCompactor", self._compactor))
            self.session.run_turn(text)
            assert self.session._agent is not None
            self.agents.append(self.session._agent)
            errors = await self._drain(approve)

        # The raw count excludes summary markers and survives repeated compaction.
        messages = store.load()
        added = store.message_count - before
        current = messages[-added:] if added else []
        number = len(list(self.artifacts.glob("turn-*"))) + 1
        folder = self.artifacts / f"turn-{number:02d}"
        folder.mkdir(parents=True)
        run = MemoryTurn(
            text,
            _final_text(current),
            _tool_calls(current),
            errors,
            self.workspace,
            folder,
            self.session_root,
            _successful_checks(current),
        )
        ScenarioRunner._save_transcript(run, {})
        evidence = {
            "session": self.session.session_id,
            "same_agent_as_first_turn": self.agents[-1] is self.agents[0],
            "prefixes": self.prefixes[start:],
            "resolutions": self.resolutions[decisions:],
            "summaries": self.summaries[summaries:],
            "tails": [messages_to_dict(tail) for tail in self.tails[summaries:]],
        }
        (folder / "evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return run

    async def _drain(self, approve: bool) -> list[str]:
        errors = []
        async for event in self.session.events():
            if event.mode == "error":
                errors.append(str(event.data.get("error")))
            elif event.mode == "custom":
                if event.data.get("type") == "hitl_confirm":
                    self.session.resolve_hitl(event.data["hitl_id"], approve)
                    self.resolutions.append(approve)
                elif event.data.get("type") == "hitl_question":
                    errors.append("Unexpected question")
                    self.session.cancel_turn()
            elif event.mode == "control" and event.data.get("type") == "turn_done":
                break
        await self.session.wait_turn()
        return errors

    def _observer(self) -> Callable:
        inject = ContextInjectMiddleware.awrap_model_call

        async def observe(
            middleware: ContextInjectMiddleware,
            request: ModelRequest[AgentRuntimeContext],
            handler: Callable[[ModelRequest[AgentRuntimeContext]], Awaitable[ModelResponse]],
        ) -> ModelResponse:
            async def capture(actual: ModelRequest[AgentRuntimeContext]) -> ModelResponse:
                if actual.runtime.context.agent_scope == "main":
                    first = actual.messages[0].text
                    self.prefixes.append(first if first.startswith("<project_memory ") else "")
                return await handler(actual)

            return await inject(middleware, request, capture)

        return observe

    def _compactor(self, store: MessageStore, summarizer: Summarizer) -> HistoryCompactor:
        driver = self

        class ObservedCompactor(HistoryCompactor):
            async def maybe_compact(self, messages: list[BaseMessage]) -> list[BaseMessage]:
                result = await super().maybe_compact(messages)
                if result is not messages:
                    driver.summaries.append(result[0].text)
                    driver.tails.append(result[1:])
                return result

        return ObservedCompactor(store, summarizer, trigger_tokens=0, keep_messages=1)
