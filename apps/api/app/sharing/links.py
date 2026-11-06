from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import secrets
import sqlite3


@dataclass
class ShareLink:
    token: str
    project_id: str
    expires_at: datetime | None
    allow_download: bool
    revoked: bool = False
    organization_id: str = ""
    owner_user_id: str = ""
    created_at: str = ""


def _active(link: ShareLink, now: datetime | None = None) -> bool:
    """A link is active while it is neither revoked nor expired."""
    moment = now or datetime.now(timezone.utc)
    return not link.revoked and (link.expires_at is None or link.expires_at > moment)


def share_url_for(token: str) -> str:
    """Public web page of one share link (the web app serves /share/{token})."""
    return f"/share/{token}"


class ShareLinkService:
    def __init__(self, storage_path: str | Path | None = None) -> None:
        self._links: dict[str, ShareLink] = {}
        self._storage_path = Path(storage_path) if storage_path else None
        if self._storage_path:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize_storage()
            self._load_storage()

    def _connect(self) -> sqlite3.Connection:
        if not self._storage_path:
            raise RuntimeError("share persistence is not configured")
        connection = sqlite3.connect(self._storage_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize_storage(self) -> None:
        with self._connect() as connection:
            connection.execute("create table if not exists share_links (token text primary key, project_id text not null, expires_at text, allow_download integer not null, revoked integer not null, organization_id text not null, owner_user_id text not null, created_at text not null default '')")
            columns = {row[1] for row in connection.execute("pragma table_info(share_links)")}
            migrations = {
                "created_at": "alter table share_links add column created_at text not null default ''",
            }
            for column, statement in migrations.items():
                if column not in columns:
                    connection.execute(statement)

    def _load_storage(self) -> None:
        with self._connect() as connection:
            rows = connection.execute("select * from share_links").fetchall()
        for row in rows:
            expires_at = datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None
            self._links[row["token"]] = ShareLink(row["token"], row["project_id"], expires_at, bool(row["allow_download"]), bool(row["revoked"]), row["organization_id"], row["owner_user_id"], row["created_at"])

    def _persist(self, link: ShareLink) -> None:
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("insert into share_links values (?, ?, ?, ?, ?, ?, ?, ?) on conflict(token) do update set revoked=excluded.revoked", (link.token, link.project_id, link.expires_at.isoformat() if link.expires_at else None, int(link.allow_download), int(link.revoked), link.organization_id, link.owner_user_id, link.created_at))

    def create(self, project_id: str, *, expires_at: datetime | None, allow_download: bool, organization_id: str = "", owner_user_id: str = "") -> ShareLink:
        link = ShareLink(secrets.token_urlsafe(18), project_id, expires_at, allow_download, False, organization_id, owner_user_id, datetime.now(timezone.utc).isoformat())
        self._links[link.token] = link
        self._persist(link)
        return link

    def revoke(self, token: str) -> None:
        link = self._links[token]
        link.revoked = True
        self._persist(link)

    def get(self, token: str) -> ShareLink:
        return self._links[token]

    def list_active_for_project(self, project_id: str, organization_id: str) -> list[ShareLink]:
        """Returns the still usable share links of one work, newest first."""
        now = datetime.now(timezone.utc)
        links = [link for link in self._links.values() if link.project_id == project_id and link.organization_id == organization_id and _active(link, now)]
        return sorted(links, key=lambda link: link.created_at, reverse=True)

    def revoke_all_for_asset(self, asset_id: str, organization_id: str) -> int:
        """Revokes every still-active link of one work; returns how many changed.

        Called when a work moves to the trash: the artifact is gone from every
        listing, so an old link must stop resolving immediately instead of
        dangling against a 404.
        """
        revoked = 0
        for link in list(self._links.values()):
            if link.project_id != asset_id or link.organization_id != organization_id or link.revoked:
                continue
            link.revoked = True
            self._persist(link)
            revoked += 1
        return revoked

    def delete_for_asset(self, asset_id: str, organization_id: str) -> int:
        """Deletes every share link of one work; returns rows removed."""
        tokens = [token for token, link in self._links.items() if link.project_id == asset_id and link.organization_id == organization_id]
        for token in tokens:
            del self._links[token]
        if tokens and self._storage_path:
            with self._connect() as connection:
                connection.execute("delete from share_links where project_id = ? and organization_id = ?", (asset_id, organization_id))
        return len(tokens)

    def is_accessible(self, token: str) -> bool:
        link = self._links.get(token)
        return bool(link and _active(link))


class PostgresShareLinkService(ShareLinkService):
    def __init__(self, database_url: str) -> None:
        super().__init__()
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL share link service requires psycopg") from exc
        self._psycopg, self._database_url = psycopg, database_url
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("create table if not exists runtime_share_links (token text primary key, project_id text not null, expires_at timestamptz, allow_download boolean not null, revoked boolean not null, organization_id text not null, owner_user_id text not null, created_at text not null default '')")
            cursor.execute("alter table runtime_share_links add column if not exists created_at text not null default ''")

    def _connect_postgres(self):
        return self._psycopg.connect(self._database_url)
    @staticmethod
    def _link(row) -> ShareLink:
        """Maps one runtime_share_links row (8 columns) onto ShareLink."""
        return ShareLink(str(row[0]), str(row[1]), row[2], bool(row[3]), bool(row[4]), str(row[5]), str(row[6]), str(row[7] or ""))
    def _persist(self, link: ShareLink) -> None:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("insert into runtime_share_links (token, project_id, expires_at, allow_download, revoked, organization_id, owner_user_id, created_at) values (%s,%s,%s,%s,%s,%s,%s,%s) on conflict(token) do update set revoked=excluded.revoked", (link.token, link.project_id, link.expires_at, link.allow_download, link.revoked, link.organization_id, link.owner_user_id, link.created_at))
    def get(self, token: str) -> ShareLink:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("select token, project_id, expires_at, allow_download, revoked, organization_id, owner_user_id, created_at from runtime_share_links where token = %s", (token,))
            row = cursor.fetchone()
        if row is None:
            raise KeyError(token)
        return self._link(row)
    def list_active_for_project(self, project_id: str, organization_id: str) -> list[ShareLink]:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("select token, project_id, expires_at, allow_download, revoked, organization_id, owner_user_id, created_at from runtime_share_links where project_id = %s and organization_id = %s order by created_at desc", (project_id, organization_id))
            rows = cursor.fetchall()
        now = datetime.now(timezone.utc)
        return [link for link in (self._link(row) for row in rows) if _active(link, now)]
    def revoke(self, token: str) -> None:
        link = self.get(token)
        link.revoked = True
        self._persist(link)
    def revoke_all_for_asset(self, asset_id: str, organization_id: str) -> int:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("update runtime_share_links set revoked = true where project_id = %s and organization_id = %s and revoked = false", (asset_id, organization_id))
            return int(cursor.rowcount or 0)
    def delete_for_asset(self, asset_id: str, organization_id: str) -> int:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("delete from runtime_share_links where project_id = %s and organization_id = %s", (asset_id, organization_id))
            return int(cursor.rowcount or 0)
    def is_accessible(self, token: str) -> bool:
        try:
            link = self.get(token)
        except KeyError:
            return False
        return _active(link)
