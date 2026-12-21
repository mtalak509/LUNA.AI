"""The live harness must close session-owned processes before its event loop ends."""

import os
from types import SimpleNamespace

import pytest

from core.agent.base import StreamEvent
from core.agent.session import AgentSession
from core.agent.shell.models import ShellArgs
from core.agent.shell.shell_manager import ShellManager
from tests.evals.harness import ScenarioRunner


@pytest.mark.parametrize("fail", [False, True])
async def test_play_turn_closes_background_tasks_on_success_and_agent_error(tmp_path, fail):
    manager = ShellManager(tmp_path)

    async def run_stream(_text, **_kwargs):
        if fail:
            raise RuntimeError("agent failed")
        yield StreamEvent("main", "custom", {"done": True})

    agent = SimpleNamespace(
        agent_config=SimpleNamespace(shell_manager=manager), run_stream=run_stream
    )
    session = AgentSession(
        agent,
        session_id="eval",
        profile="standalone",
        permission_mode="act",
        decision_mode="accept_all",
    )
    command = "Start-Sleep 300" if os.name == "nt" else "sleep 300"
    task = await manager.run(
        manager.prepare_run(
            ShellArgs(action="run", command=command, background=True),
            default_cwd=tmp_path,
            creator="main",
        )
    )
    try:
        errors = await ScenarioRunner._play_turn(session, "hello")
        assert bool(errors) is fail
        assert manager.status(task.task_id).status == "stopped"
        assert manager.status(task.task_id).reason == "session_closed"
    finally:
        await session.close()


def test_live_scenarios_share_the_judges_event_loop(tmp_path, monkeypatch):
    from deepeval.dataset import Golden
    from deepeval.utils import get_or_create_event_loop

    from core import config
    from tests.evals import harness

    monkeypatch.setattr(config, "LUNA_HOME", tmp_path)
    monkeypatch.setattr(harness, "LUNA_HOME", tmp_path)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    draft = config.SetupDraft(config.get_config())
    draft.edit("ollama")
    draft.use_anonymous()
    draft.select_default("offline")
    config.save_settings(tmp_path, draft)

    (tmp_path / "workspaces/start").mkdir(parents=True)
    runner = ScenarioRunner(tmp_path / "runs", tmp_path / "workspaces")
    loop = get_or_create_event_loop()
    seen = []

    async def play(_session, _text, observe):
        import asyncio

        assert observe is None
        seen.append(asyncio.get_running_loop())
        return []

    def build(*args, **kwargs):
        assert kwargs["model_binding"].model_id == "offline"
        assert kwargs["config_home"] == tmp_path
        return object()

    monkeypatch.setattr(harness, "build_session_agent", build)
    monkeypatch.setattr(harness, "init_process", lambda root: root)
    monkeypatch.setattr(ScenarioRunner, "_play_turn", staticmethod(play))
    for scenario in ("first", "second"):
        runner.run(
            Golden(input="hi", additional_metadata={"scenario": scenario, "workspace": "start"})
        )
    assert seen == [loop, loop]
    assert not loop.is_closed()
