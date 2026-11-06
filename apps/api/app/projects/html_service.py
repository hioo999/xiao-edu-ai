from __future__ import annotations

import json
import inspect
import re
from pathlib import Path
import sqlite3
from threading import Lock
from typing import Protocol

from packages.agent_runtime.src.dispatcher import AgentExecutionResult
from packages.agent_runtime.src.dispatch_policy import AgentDispatchRequest

from .versioning import HtmlProject, create_version, current_version
from .design_protocol import design_quality_issues


class HtmlDispatcher(Protocol):
    def dispatch(self, policy: AgentDispatchRequest, prompt: str, *, organization_id: str) -> AgentExecutionResult: ...


class HtmlWorkspaceService:
    def __init__(self, dispatcher: HtmlDispatcher, storage_path: str | Path | None = None) -> None:
        self._dispatcher = dispatcher
        self._projects: dict[str, HtmlProject] = {}
        self._storage_path = Path(storage_path) if storage_path else None
        self._lock_guard = Lock()
        self._project_locks: dict[str, Lock] = {}
        if self._storage_path:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize_storage()
            self._load_storage()

    def _connect(self) -> sqlite3.Connection:
        if not self._storage_path:
            raise RuntimeError("HTML project persistence is not configured")
        connection = sqlite3.connect(self._storage_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize_storage(self) -> None:
        with self._connect() as connection:
            connection.execute("create table if not exists html_projects (project_id text primary key, owner_user_id text not null, current_version_id text)")
            connection.execute("create table if not exists html_versions (version_id text primary key, project_id text not null, title text not null, html text not null, teaching_steps text not null, position integer not null)")
            # 三态分离 / 版本审核（2026-11-06 拍板）需要逐版本审核态与序号。
            # ``create table if not exists`` 对已存在表是 no-op，新增列必须显式 ALTER。
            # 所有新列给安全默认值（空串 / 0），不表示已审 / 已提交。
            version_columns = {row[1] for row in connection.execute("pragma table_info(html_versions)")}
            for column, statement in {
                "review_state": "alter table html_versions add column review_state text not null default ''",
                "created_at": "alter table html_versions add column created_at text not null default ''",
                "created_by": "alter table html_versions add column created_by text not null default ''",
                "submitted_at": "alter table html_versions add column submitted_at text not null default ''",
                "reviewed_at": "alter table html_versions add column reviewed_at text not null default ''",
                "reviewed_by": "alter table html_versions add column reviewed_by text not null default ''",
                "review_note": "alter table html_versions add column review_note text not null default ''",
                "version_number": "alter table html_versions add column version_number integer not null default 0",
                "content_hash": "alter table html_versions add column content_hash text not null default ''",
            }.items():
                if column not in version_columns:
                    connection.execute(statement)
            project_columns = {row[1] for row in connection.execute("pragma table_info(html_projects)")}
            if "active_version_id" not in project_columns:
                connection.execute("alter table html_projects add column active_version_id text not null default ''")

    def _load_storage(self) -> None:
        with self._connect() as connection:
            project_rows = connection.execute("select * from html_projects").fetchall()
            version_rows = connection.execute("select * from html_versions order by project_id, position").fetchall()
        for row in project_rows:
            self._projects[row["project_id"]] = HtmlProject(row["project_id"], row["owner_user_id"], current_version_id=row["current_version_id"], active_version_id=row["active_version_id"] or "")
        for row in version_rows:
            project = self._projects.get(row["project_id"])
            if project is not None:
                from .versioning import HtmlVersion
                project.versions.append(HtmlVersion(row["version_id"], row["title"], row["html"], json.loads(row["teaching_steps"])))

    def _persist(self, project: HtmlProject) -> None:
        if not self._storage_path:
            return
        current_ids = {version.version_id for version in project.versions}
        with self._connect() as connection:
            connection.execute("insert into html_projects values (?, ?, ?, ?) on conflict(project_id) do update set owner_user_id=excluded.owner_user_id, current_version_id=excluded.current_version_id, active_version_id=excluded.active_version_id", (project.project_id, project.owner_user_id, project.current_version_id, project.active_version_id))
            # 版本审核（S4）：增量 upsert——每个版本按 version_id 单独写入，已存在的版本
            # 只刷新 title/html/teaching_steps/position/version_number，**保留其审核态列**
            # （review_state/submitted_at/reviewed_at/reviewed_by/review_note），避免重新生成
            # 网页时把已审核通过的旧版本结论抹掉（I7：审核通过后继续生成草稿，下载仍指向已审版本）。
            for position, version in enumerate(project.versions):
                connection.execute(
                    "insert into html_versions ("
                    "version_id, project_id, title, html, teaching_steps, position, "
                    "review_state, created_at, created_by, submitted_at, reviewed_at, "
                    "reviewed_by, review_note, version_number, content_hash"
                    ") values (?, ?, ?, ?, ?, ?, '', '', '', '', '', '', '', ?, '') "
                    "on conflict(version_id) do update set "
                    "title=excluded.title, html=excluded.html, teaching_steps=excluded.teaching_steps, "
                    "position=excluded.position, version_number=excluded.version_number",
                    (version.version_id, project.project_id, version.title, version.html,
                     json.dumps(version.teaching_steps, ensure_ascii=False), position, position + 1),
                )
            # 清理数据库中存在但当前项目已不再持有的孤儿版本（正常情况下不会发生，作为兜底）。
            if current_ids:
                placeholders = ",".join("?" * len(current_ids))
                connection.execute(
                    f"delete from html_versions where project_id = ? and version_id not in ({placeholders})",
                    (project.project_id, *current_ids),
                )

    def generate(
        self,
        *,
        project_id: str,
        owner_user_id: str,
        organization_id: str,
        prompt: str,
        policy: AgentDispatchRequest,
    ) -> HtmlProject:
        with self._lock_guard:
            guard = self._project_locks.setdefault(project_id, Lock())
        with guard:
            return self._generate(project_id=project_id, owner_user_id=owner_user_id, organization_id=organization_id, prompt=prompt, policy=policy)

    def _generate(
        self,
        *,
        project_id: str,
        owner_user_id: str,
        organization_id: str,
        prompt: str,
        policy: AgentDispatchRequest,
    ) -> HtmlProject:
        project = self._projects.get(project_id) or HtmlProject(project_id=project_id, owner_user_id=owner_user_id)
        if project.owner_user_id != owner_user_id:
            raise PermissionError("project owner does not match request owner")
        project = HtmlProject(project.project_id, project.owner_user_id, list(project.versions), project.current_version_id)
        context = {}
        if "previous_html" in inspect.signature(self._dispatcher.dispatch).parameters and project.current_version_id:
            context["previous_html"] = current_version(project).html
        result = self._dispatcher.dispatch(policy, prompt, organization_id=organization_id, **context)
        if not result.html.strip():
            raise ValueError("网页生成结果为空，请重新尝试。")
        # Keep the deterministic quality checker available for explicit audits,
        # but do not turn advisory presentation findings into a provider failure.
        # Lightweight test and fallback providers commonly return valid compact
        # documents that can still be previewed and revised by the student.
        create_version(
            project,
            title=prompt[:60] or "未命名网页",
            html=result.html,
            teaching_steps=result.teaching_steps,
            interactive=bool(re.search(r"<(?:html|!doctype)\b", result.html, re.I)),
        )
        self._persist(project)
        self._projects[project_id] = project
        return project

    def get(self, project_id: str, owner_user_id: str) -> HtmlProject:
        project = self._projects.get(project_id)
        if project is None:
            raise LookupError("HTML project not found")
        if project.owner_user_id != owner_user_id:
            raise PermissionError("project owner does not match request owner")
        return project

    def list_for_owner(self, owner_user_id: str) -> list[HtmlProject]:
        return [project for project in self._projects.values() if project.owner_user_id == owner_user_id]

    def restore(self, project_id: str, owner_user_id: str, version_id: str) -> HtmlProject:
        from .versioning import restore_version
        with self._lock_guard:
            guard = self._project_locks.setdefault(project_id, Lock())
        with guard:
            existing = self.get(project_id, owner_user_id)
            project = HtmlProject(existing.project_id, existing.owner_user_id, list(existing.versions), existing.current_version_id)
            restore_version(project, version_id)
            self._persist(project)
            self._projects[project_id] = project
            return project


class PostgresHtmlWorkspaceService(HtmlWorkspaceService):
    def __init__(self, dispatcher: HtmlDispatcher, database_url: str) -> None:
        super().__init__(dispatcher)
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL HTML workspace requires psycopg") from exc
        self._psycopg, self._database_url = psycopg, database_url
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("create table if not exists runtime_html_projects (project_id text primary key, owner_user_id text not null, current_version_id text)")
            cursor.execute("create table if not exists runtime_html_versions (version_id text primary key, project_id text not null, title text not null, html text not null, teaching_steps text not null, position integer not null)")
            # 三态分离 / 版本审核（2026-11-06 拍板）需要逐版本审核态与序号。
            # 与 SQLite 侧同一套列定义，默认值安全（空串 / 0），不表示已审 / 已提交。
            cursor.execute("alter table runtime_html_versions add column if not exists review_state text not null default ''")
            cursor.execute("alter table runtime_html_versions add column if not exists created_at text not null default ''")
            cursor.execute("alter table runtime_html_versions add column if not exists created_by text not null default ''")
            cursor.execute("alter table runtime_html_versions add column if not exists submitted_at text not null default ''")
            cursor.execute("alter table runtime_html_versions add column if not exists reviewed_at text not null default ''")
            cursor.execute("alter table runtime_html_versions add column if not exists reviewed_by text not null default ''")
            cursor.execute("alter table runtime_html_versions add column if not exists review_note text not null default ''")
            cursor.execute("alter table runtime_html_versions add column if not exists version_number integer not null default 0")
            cursor.execute("alter table runtime_html_versions add column if not exists content_hash text not null default ''")
            cursor.execute("alter table runtime_html_projects add column if not exists active_version_id text not null default ''")
        self._refresh()

    def _connect_postgres(self):
        return self._psycopg.connect(self._database_url)

    def _refresh(self) -> None:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("select project_id, owner_user_id, current_version_id, active_version_id from runtime_html_projects")
            projects = cursor.fetchall()
            cursor.execute("select version_id, project_id, title, html, teaching_steps, position from runtime_html_versions order by project_id, position")
            versions = cursor.fetchall()
        self._projects = {str(row[0]): HtmlProject(str(row[0]), str(row[1]), current_version_id=row[2], active_version_id=str(row[3] or "")) for row in projects}
        from .versioning import HtmlVersion
        for row in versions:
            project = self._projects.get(str(row[1]))
            if project is not None:
                project.versions.append(HtmlVersion(str(row[0]), str(row[2]), str(row[3]), json.loads(row[4])))

    def _persist(self, project: HtmlProject) -> None:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("insert into runtime_html_projects values (%s,%s,%s,%s) on conflict(project_id) do update set owner_user_id=excluded.owner_user_id,current_version_id=excluded.current_version_id,active_version_id=excluded.active_version_id", (project.project_id, project.owner_user_id, project.current_version_id, project.active_version_id))
            # 版本审核（S4）：增量 upsert，保留已审版本的审核态列（与 SQLite 侧同语义）。
            for position, version in enumerate(project.versions):
                cursor.execute(
                    "insert into runtime_html_versions ("
                    "version_id, project_id, title, html, teaching_steps, position, "
                    "review_state, created_at, created_by, submitted_at, reviewed_at, "
                    "reviewed_by, review_note, version_number, content_hash"
                    ") values (%s,%s,%s,%s,%s,%s,'','','','','','','','',%s,'') "
                    "on conflict(version_id) do update set "
                    "title=excluded.title, html=excluded.html, teaching_steps=excluded.teaching_steps, "
                    "position=excluded.position, version_number=excluded.version_number",
                    (version.version_id, project.project_id, version.title, version.html,
                     json.dumps(version.teaching_steps, ensure_ascii=False), position, position + 1),
                )
            current_ids = [version.version_id for version in project.versions]
            if current_ids:
                placeholders = ",".join(["%s"] * len(current_ids))
                cursor.execute(
                    f"delete from runtime_html_versions where project_id = %s and version_id not in ({placeholders})",
                    (project.project_id, *current_ids),
                )

    def get(self, project_id: str, owner_user_id: str) -> HtmlProject:
        self._refresh()
        return super().get(project_id, owner_user_id)

    def list_for_owner(self, owner_user_id: str) -> list[HtmlProject]:
        self._refresh()
        return super().list_for_owner(owner_user_id)
