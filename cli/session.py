"""CLI conversation selection over the shared filesystem session catalog."""

from __future__ import annotations

from pathlib import Path

from cli.config import state
from cli.history import render_history
from core.agent.bootstrap import build_agent_factory, init_process
from core.agent.catalog import CatalogEntry
from core.agent.messages import MessageStore
from core.agent.procedures import INIT_PROMPT_REL, load_agent_prompt
from core.agent.session import AgentSession, SessionManager
from core.agent.tools.fs_paths import PathScope
from core.agent.workspace import SavedFile, WorkspaceError, WorkspaceManager
from core.config import LUNA_HOME, ModelBinding, load_settings


class ProjectSessions:
    """A prospective conversation needs only its project until the first durable action."""

    def __init__(
        self, manager: SessionManager, project: Path, *, procedures_root: Path | None = None
    ) -> None:
        self.manager = manager
        self.procedures_root = procedures_root or manager.catalog.root.parent / "procedures"
        self.launch_project = project.resolve()
        self.project = self.launch_project
        self.selected: str | None = None

    def init_memory_prompt(self) -> str:
        text = load_agent_prompt(self.procedures_root, INIT_PROMPT_REL)
        if not text:
            raise ValueError("The procedure is empty.")
        return text

    @property
    def entry(self) -> CatalogEntry | None:
        return self.manager.catalog.read(self.selected) if self.selected is not None else None

    def current_binding(self) -> ModelBinding | None:
        entry = self.entry
        if entry is not None:
            return entry.model_binding
        return load_settings(self.manager.catalog.root.parent).default_model

    @property
    def view_only(self) -> bool:
        return self.selected is not None and self.current_binding() is None

    @property
    def workspace(self) -> Path:
        entry = self.entry
        return entry.workspace if entry else self.project

    def scope(self) -> PathScope:
        entry = self.entry
        home = self.manager.catalog.root.parent
        return PathScope(
            agent_scope="main",
            workspace_path=entry.workspace if entry else self.project,
            session_root=entry.root if entry else self.manager.catalog.root / ".transient",
            home=home,
        )

    def new_session(self) -> None:
        try:
            entry = self.entry
        except KeyError:
            entry = None
        if entry and entry.project and entry.workspace.is_dir():
            self.project = entry.workspace
        elif entry or self.selected is not None:
            self.project = self.launch_project
        self.selected = None

    def attach(self, source: Path, *, overwrite: bool) -> SavedFile:
        def save(entry: CatalogEntry) -> SavedFile:
            host = entry.workspace / source.expanduser()
            workspace = WorkspaceManager(workspace_path=entry.workspace, session_root=entry.root)
            resolved = host.resolve()
            if resolved.is_relative_to(self.manager.catalog.root.parent.resolve()):
                if entry.project is not None or not resolved.is_relative_to(
                    workspace.workspace_path
                ):
                    raise WorkspaceError("Attachment source is outside this workspace")
                workspace.scope.resolve_read(
                    resolved.relative_to(workspace.workspace_path).as_posix()
                )
            return workspace.attach_from_host(resolved, rel=host.name, overwrite=overwrite)

        if self.selected is None:
            with self.manager.catalog.creating(
                "standalone",
                self.project,
                permission_mode=state["perm"],
                decision_mode=state["dec"],
            ) as entry:
                saved = save(entry)
            self.selected = entry.session_id
            return saved

        with self.manager.attachment_mutation(self.selected):
            return save(self.manager.catalog.read(self.selected))

    def runner(self) -> AgentSession:
        session: AgentSession | None
        if self.selected is None:
            self.selected, session = self.manager.create_session(
                "standalone",
                project=self.project,
                permission_mode=state["perm"],
                decision_mode=state["dec"],
            )
        else:
            session = self.manager.get_session(self.selected)
            if session is None:
                raise KeyError(f"Session no longer exists: {self.selected}")
        session.refresh_modes()
        state["perm"] = session.permission_mode
        state["dec"] = session.decision_mode
        return session

    def select(self, session_id: str) -> CatalogEntry:
        entry = self.manager.catalog.read(session_id)
        self.selected = entry.session_id
        state["perm"] = entry.permission_mode
        state["dec"] = entry.decision_mode
        return entry

    def print_history(self) -> None:
        if self.selected is None:
            return
        entry = self.manager.ownership.observe(self.selected)
        print(f"Session {entry.session_id} ({entry.turn_status})\nWorkspace: {entry.workspace}")
        render_history(MessageStore(entry.root).load_ui_messages())


def set_modes(*, permission_mode: str | None = None, decision_mode: str | None = None) -> None:
    current: ProjectSessions | None = state["projects"]
    if current is not None and current.selected is not None:
        if current.view_only:
            print("Legacy conversation is view-only. Use /reset to start a new session.")
            return
        session = current.manager.get_session(current.selected)
        if session is None:
            raise KeyError("Session no longer exists")
        session.set_modes(permission_mode=permission_mode, decision_mode=decision_mode)
        state["perm"] = session.permission_mode
        state["dec"] = session.decision_mode
    else:
        state["perm"] = permission_mode or state["perm"]
        state["dec"] = decision_mode or state["dec"]


def projects() -> ProjectSessions:
    current = state["projects"]
    if current is None:
        raise RuntimeError("CLI session manager is unavailable")
    return current


def bootstrap_process() -> ProjectSessions:
    procedures = init_process(LUNA_HOME)
    manager = SessionManager(LUNA_HOME / "sessions", build_agent_factory(procedures))
    return ProjectSessions(manager, Path.cwd(), procedures_root=procedures)
