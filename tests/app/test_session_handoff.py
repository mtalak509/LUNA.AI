"""Two local interfaces share the catalog. Each retains its own runner and event stream."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage, HumanMessage

from core.agent.base import StreamEvent
from core.agent.messages import MessageStore
from core.agent.session import SessionManager
from core.app.routes.turn import events
from core.app.server import create_app


@pytest.fixture
async def interfaces(tmp_path):
    root = tmp_path / "home" / "sessions"
    gate = asyncio.Event()
    started = asyncio.Event()
    builds = []

    class Agent:
        def __init__(self, session_root, *, workspace_path=None):
            self.store = MessageStore(session_root)
            self.zone = workspace_path or session_root / "workspace"
            builds.append(self.zone)

        async def run_stream(self, text, **modes):
            self.store.append([HumanMessage(text)])
            if text == "pause":
                started.set()
                await gate.wait()
            (self.zone / "last.txt").write_text(text)
            self.store.append([AIMessage("saved " + text)])
            yield StreamEvent("main", "custom", {"saved": text})

    cli = SessionManager(root, {"standalone": Agent})
    web = SessionManager(root, {"standalone": Agent})
    app = create_app()
    app.state.sessions = web
    app.state.session_root = root
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, web, cli, gate, started, builds
    finally:
        gate.set()
        await cli.close()
        await web.close()


async def test_http_observes_cli_and_hands_back_after_rebind(interfaces, tmp_path):
    http, web, cli, gate, started, builds = interfaces
    project = tmp_path / "project"
    project.mkdir()
    sid, running = cli.create_session("standalone", project=project)
    url = f"/sessions/{sid}"
    running.run_turn("pause")
    await asyncio.wait_for(started.wait(), 2)
    before = list(builds)
    history = (await http.get(url + "/history")).json()
    assert history["is_busy"] and history["messages"][0]["data"]["content"] == "pause"
    assert (await http.get("/sessions")).json()[0]["revision"] == history["revision"]
    assert builds == before
    assert (await http.post(url + "/turn", json={"text": "racing"})).status_code == 409
    assert (await http.post(url + "/attachments", files={"file": ("a", b"a")})).status_code == 409
    assert (await http.delete(url)).status_code == 409
    assert (await http.post(url + "/stop")).status_code == 409
    gate.set()
    await running.wait_turn()
    done = (await http.get(url + "/history")).json()
    assert not done["is_busy"] and done["revision"] > history["revision"]
    assert done["messages"][-1]["data"]["content"] == "saved pause"

    moved = project.rename(tmp_path / "moved")
    assert not (await http.get(url + "/history")).json()["available"]
    assert (await http.post(url + "/turn", json={"text": "missing"})).status_code == 422
    assert (await http.patch(url + "/workspace", json={"path": str(moved)})).status_code == 422
    response = await http.patch(url + "/workspace", json={"path": str(moved), "confirmed": True})
    assert response.status_code == 200
    assert response.json()["workspace_path"] == str(moved)
    run = await http.post(url + "/turn", json={"text": "browser"})
    assert run.status_code == 202
    local = web.get_session(sid)
    await local.wait_turn()
    stream = await events(local)
    frame = await asyncio.wait_for(anext(stream.body_iterator), 2)
    assert '"saved": "browser"' in frame
    await stream.body_iterator.aclose()
    running.run_turn("back in cli")
    await running.wait_turn()
    assert (moved / "last.txt").read_text() == "back in cli"
    assert not project.exists()
    assert (await http.delete(url)).status_code == 204
    assert moved.is_dir()


async def test_missing_directory_history_without_building_agent(interfaces, tmp_path):
    http, _, cli, _, _, builds = interfaces
    project = tmp_path / "project"
    project.mkdir()
    create = await http.post("/sessions", json={"profile": "standalone", "project": str(project)})
    assert create.status_code == 201
    sid = create.json()["session_id"]
    assert cli.catalog.read(sid).workspace == project
    project.rmdir()
    before = len(builds)
    cli.catalog.update(cli.catalog.read(sid), turn_status="running")
    info = await http.get(f"/sessions/{sid}/history")
    assert info.status_code == 200
    assert info.json()["turn_status"] == "interrupted"
    assert not info.json()["available"]
    assert len(builds) == before


async def test_managed_upload_persists_across_server_restart(interfaces):
    http, web, _, _, _, _ = interfaces
    sid = (await http.post("/sessions", json={"profile": "standalone"})).json()["session_id"]
    url = f"/sessions/{sid}"
    before = (await http.get(url + "/history")).json()["revision"]
    upload = await http.post(url + "/attachments", files={"file": ("letter.txt", b"private")})
    assert upload.status_code == 201
    await web.close()

    def unexpected_agent(*args, **kwargs):
        pytest.fail("Reading saved sessions should not start an agent")

    restarted = SessionManager(web.catalog.root, {"standalone": unexpected_agent})
    app = create_app()
    app.state.sessions = restarted
    app.state.session_root = web.catalog.root
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as reader:
            listing = (await reader.get("/sessions")).json()
            assert [entry["session_id"] for entry in listing] == [sid]
            assert listing[0]["revision"] > before
            assert (await reader.get(url + "/history")).json()["available"]
            files = (await reader.get(url + "/attachments")).json()["files"]
            assert files[0]["uri"] == "luna://attachments/letter.txt"
            assert (await reader.get(url + "/attachments/letter.txt")).content == b"private"
            assert (await reader.get(url + "/fs/tree")).json() == []
    finally:
        await restarted.close()


async def test_open_cli_observes_http_mode_changes_before_next_turn(
    interfaces, tmp_path, monkeypatch
):
    from cli.config import state
    from cli.session import ProjectSessions

    http, _, cli, _, _, _ = interfaces
    project = tmp_path / "project"
    project.mkdir()
    current = ProjectSessions(cli, project)
    monkeypatch.setitem(state, "projects", current)
    monkeypatch.setitem(state, "perm", "act")
    monkeypatch.setitem(state, "dec", "accept_all")
    session = current.runner()
    url = f"/sessions/{session.session_id}"
    result = await http.post(
        url + "/mode", json={"permission_mode": "plan", "decision_mode": "confirm"}
    )
    assert result.status_code == 200
    current.runner().run_turn("cli")
    await session.wait_turn()
    record = cli.catalog.read(session.session_id)
    assert (record.permission_mode, record.decision_mode) == ("plan", "confirm")
    assert (session.permission_mode, session.decision_mode) == ("plan", "confirm")
    assert state["dec"] == "confirm"
