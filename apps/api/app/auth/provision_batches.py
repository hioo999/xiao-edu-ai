from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import sqlite3


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _batch_payload(row: tuple[object, ...]) -> dict[str, object]:
    return {
        "batchId": row[0],
        "organizationId": row[1],
        "operatorId": row[2],
        "prefix": row[3],
        "classId": row[4],
        "requested": row[5],
        "created": row[6],
        "initialCredits": row[7],
        "expiresAt": row[8],
        "createdAt": row[9],
        "usernames": json.loads(str(row[10] or "[]")),
    }


class ProvisionBatchStore:
    """按批记录账号分发结果。

    PRD 5.1 要「总数、成功数、失败数、失败原因、批次号、操作者、时间」。原先批量开户只
    回一份内存里的清单，页面一刷新就没了：管理员第二天想知道「昨天那批开了几个、为什么
    少了两个」，只能翻审计日志里一行 `students.provisioned`，看不到具体账号。

    ``requested - created`` 就是被跳过的数量（前缀命名与现有账号冲突时生成器会让位），
    这里既存请求数也存实际写入的账号，不把两者混成一个数字。
    """

    def __init__(self, storage_path: str | Path | None = None) -> None:
        self._storage_path = Path(storage_path) if storage_path else None
        if self._storage_path:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize_storage()

    def _connect(self) -> sqlite3.Connection:
        if not self._storage_path:
            raise RuntimeError("provision batch persistence is not configured")
        return sqlite3.connect(self._storage_path)

    def _initialize_storage(self) -> None:
        with self._connect() as connection:
            connection.execute(
                "create table if not exists account_provision_batches (batch_id text primary key, organization_id text not null, operator_id text not null, prefix text not null, class_id text not null, requested integer not null, created integer not null, initial_credits integer not null, expires_at text, created_at text not null, usernames text not null default '[]')"
            )

    def record(
        self,
        *,
        organization_id: str,
        operator_id: str,
        prefix: str,
        class_id: str,
        requested: int,
        usernames: list[str],
        initial_credits: int,
        expires_at: str | None,
    ) -> dict[str, object]:
        batch_id = f"STU-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2)}"
        created_at = _now_iso()
        payload = (batch_id, organization_id, operator_id, prefix, class_id, requested, len(usernames), initial_credits, expires_at, created_at, json.dumps(usernames, ensure_ascii=False))
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("insert into account_provision_batches values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", payload)
        return _batch_payload(payload)

    def list_for_organization(self, organization_id: str, limit: int = 20) -> list[dict[str, object]]:
        if not self._storage_path:
            return []
        with self._connect() as connection:
            rows = connection.execute(
                "select batch_id, organization_id, operator_id, prefix, class_id, requested, created, initial_credits, expires_at, created_at, usernames from account_provision_batches where organization_id = ? order by created_at desc limit ?",
                (organization_id, limit),
            ).fetchall()
        return [_batch_payload(row) for row in rows]


class PostgresProvisionBatchStore(ProvisionBatchStore):
    def __init__(self, database_url: str) -> None:
        super().__init__(None)
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL provision batch store requires psycopg") from exc
        self._psycopg, self._database_url = psycopg, database_url
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute(
                "create table if not exists runtime_account_provision_batches (batch_id text primary key, organization_id text not null, operator_id text not null, prefix text not null, class_id text not null, requested integer not null, created integer not null, initial_credits integer not null, expires_at text, created_at text not null, usernames text not null default '[]')"
            )

    def _connect_postgres(self):
        return self._psycopg.connect(self._database_url)

    def record(self, *, organization_id: str, operator_id: str, prefix: str, class_id: str, requested: int, usernames: list[str], initial_credits: int, expires_at: str | None) -> dict[str, object]:
        batch_id = f"STU-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2)}"
        created_at = _now_iso()
        payload = (batch_id, organization_id, operator_id, prefix, class_id, requested, len(usernames), initial_credits, expires_at, created_at, json.dumps(usernames, ensure_ascii=False))
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("insert into runtime_account_provision_batches values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", payload)
        return _batch_payload(payload)

    def list_for_organization(self, organization_id: str, limit: int = 20) -> list[dict[str, object]]:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute(
                "select batch_id, organization_id, operator_id, prefix, class_id, requested, created, initial_credits, expires_at, created_at, usernames from runtime_account_provision_batches where organization_id = %s order by created_at desc limit %s",
                (organization_id, limit),
            )
            rows = cursor.fetchall()
        return [_batch_payload(row) for row in rows]
