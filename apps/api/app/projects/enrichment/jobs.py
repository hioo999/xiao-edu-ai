"""富化（enrichment）子系统的任务账本。

为什么要独立一张表而不是复用 ``media_jobs``：``media_jobs`` 是学生下单的账本，
每条记录绑着积分预留与供应商任务轮询；封面/简介是平台自己的运维任务，没有
预留、没有轮询，混进去会让 ``sweep_orphan_reservations`` 凭空多出一批「查不到
归属的预留」。分表是唯一能让两套语义互不污染的做法。

SQLite 与 PostgreSQL 双实现，方法签名完全一致，调用方不感知后端。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import uuid

#: 富化任务的两种类型。
JOB_KINDS = ("cover", "summary")

#: 任务状态机取值。
QUEUED = "queued"
RUNNING = "running"
SUCCEEDED = "succeeded"
FAILED = "failed"
JOB_STATES = (QUEUED, RUNNING, SUCCEEDED, FAILED)

#: 重试退避上限（秒）。指数退避到 300 秒即封顶，避免长尾任务把队列堵住。
MAX_RETRY_DELAY_SECONDS = 300

#: ``count_today`` / ``count_for_asset`` 只统计真正打过模型的任务，
#: ``queued`` 还没花钱，不计入。
_ATTEMPTED_STATES = (RUNNING, SUCCEEDED, FAILED)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def retry_delay_seconds(attempts: int) -> int:
    """``delay = min(300, 2 ** (attempts-1))``；attempts=1 → 1 秒，8 → 128 秒。"""
    exponent = max(0, int(attempts) - 1)
    return min(MAX_RETRY_DELAY_SECONDS, 2**exponent)


def next_attempt_iso(attempts: int) -> str:
    return _iso(_now() + timedelta(seconds=retry_delay_seconds(attempts)))


@dataclass(frozen=True)
class EnrichmentJob:
    """一条富化任务。

    ``force`` 记录「这条任务是管理员显式要求覆盖生成的」。它只对**本次任务**
    生效：worker 处理到 ``force`` 任务时才允许越过 ``cover_locked`` /
    ``summary_locked``，锁本身不会被改写。
    """

    job_id: str
    asset_id: str
    organization_id: str
    kind: str
    state: str
    attempts: int
    next_attempt_at: str
    error: str
    created_at: str
    updated_at: str
    force: bool = False

    @property
    def is_terminal(self) -> bool:
        return self.state in {SUCCEEDED, FAILED}


def new_job_id() -> str:
    return f"enrich-{uuid.uuid4().hex[:12]}"


class EnrichmentJobStore:
    """SQLite 版任务账本（默认存储）。"""

    def __init__(self, storage_path: str | Path | None = None) -> None:
        self._storage_path = Path(storage_path) if storage_path else None
        if self._storage_path:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize_storage()

    # -- 基础设施 ---------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        if not self._storage_path:
            raise RuntimeError("enrichment persistence is not configured")
        # 三进程（api / media worker / enrichment worker）同时写 platform.db，
        # 默认 5 秒 busy timeout 会偶发 database is locked，这里显式拉长。
        connection = sqlite3.connect(self._storage_path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize_storage(self) -> None:
        with self._connect() as connection:
            connection.execute("""create table if not exists asset_enrichment_jobs (
                job_id text primary key, asset_id text not null, organization_id text not null,
                kind text not null, state text not null, attempts integer not null default 0,
                next_attempt_at text not null default '', error text not null default '',
                created_at text not null, updated_at text not null,
                force integer not null default 0
            )""")
            # 自愈：``force`` 是后加的列，存量库（含本轮上线前的库）不会有。
            self._ensure_force_column(connection)
            connection.execute("create index if not exists asset_enrichment_jobs_state_idx on asset_enrichment_jobs (state, next_attempt_at)")
            connection.execute("create index if not exists asset_enrichment_jobs_asset_idx on asset_enrichment_jobs (asset_id, kind)")

    @staticmethod
    def _ensure_force_column(connection: sqlite3.Connection) -> None:
        """老库补 ``force`` 列；已有则什么都不做（可反复执行）。"""
        columns = {str(row["name"]) for row in connection.execute("pragma table_info(asset_enrichment_jobs)")}
        if "force" not in columns:
            connection.execute("alter table asset_enrichment_jobs add column force integer not null default 0")

    @staticmethod
    def _row(row) -> EnrichmentJob:
        return EnrichmentJob(
            job_id=str(row["job_id"]), asset_id=str(row["asset_id"]),
            organization_id=str(row["organization_id"]), kind=str(row["kind"]),
            state=str(row["state"]), attempts=int(row["attempts"]),
            next_attempt_at=str(row["next_attempt_at"] or ""), error=str(row["error"] or ""),
            created_at=str(row["created_at"]), updated_at=str(row["updated_at"]),
            force=bool(row["force"]),
        )

    # -- 写入 -------------------------------------------------------------
    def enqueue(self, asset_id: str, organization_id: str, kind: str, *, force: bool = False) -> tuple[EnrichmentJob, bool]:
        """入队一条富化任务，返回 ``(job, deduplicated)``。

        同一 ``asset_id + kind`` 已有 queued/running 任务时直接返回既有任务并置
        ``deduplicated=True``，避免同一件作品被反复入队把队列刷满。

        ``force=True`` 表示「这次要越锁」，必须落到任务记录上，否则 worker 处理
        时看不出来，会静默跳过（P1 回归点）。若撞上的那条排队任务**不是** force
        的，它越不过锁，此时新建一条 force 任务而不是去重命中。
        """
        if kind not in JOB_KINDS:
            raise ValueError(f"unsupported enrichment kind: {kind}")
        now = _iso(_now())
        with self._connect() as connection:
            existing = connection.execute(
                "select * from asset_enrichment_jobs where asset_id = ? and kind = ? and state in (?, ?) order by created_at desc limit 1",
                (asset_id, kind, QUEUED, RUNNING),
            ).fetchone()
            if existing is not None and (bool(existing["force"]) or not force):
                return self._row(existing), True
            job = EnrichmentJob(new_job_id(), asset_id, organization_id, kind, QUEUED, 0, "", "", now, now, force)
            connection.execute(
                "insert into asset_enrichment_jobs (job_id, asset_id, organization_id, kind, state, attempts, next_attempt_at, error, created_at, updated_at, force) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (job.job_id, job.asset_id, job.organization_id, job.kind, job.state, job.attempts, job.next_attempt_at, job.error, job.created_at, job.updated_at, int(bool(force))),
            )
        return job, False

    def claim_next(self, now: str | None = None) -> EnrichmentJob | None:
        """取出下一条到期任务并置为 running；没有则 ``None``。

        先在事务里 select 再条件 update（``state = 'queued'``），rowcount 为 0
        说明被另一个进程抢走了，直接返回 ``None`` 而不是重试——重复认领只会让
        两个 worker 同时调一次模型。
        """
        moment = now or _iso(_now())
        with self._connect() as connection:
            row = connection.execute(
                "select * from asset_enrichment_jobs where state = ? and (next_attempt_at = '' or next_attempt_at <= ?) order by created_at limit 1",
                (QUEUED, moment),
            ).fetchone()
            if row is None:
                return None
            cursor = connection.execute(
                "update asset_enrichment_jobs set state = ?, attempts = attempts + 1, updated_at = ? where job_id = ? and state = ?",
                (RUNNING, moment, row["job_id"], QUEUED),
            )
            if cursor.rowcount != 1:
                return None
            updated = connection.execute("select * from asset_enrichment_jobs where job_id = ?", (row["job_id"],)).fetchone()
        return self._row(updated)

    def mark_running(self, job_id: str) -> None:
        self._update(job_id, state=RUNNING)

    def mark_succeeded(self, job_id: str) -> None:
        self._update(job_id, state=SUCCEEDED, error="", next_attempt_at="")

    def mark_failed(self, job_id: str, error: str, *, retry_at: str | None = None) -> None:
        """失败落账。``retry_at`` 为空表示终态失败（不再重试）。"""
        state = QUEUED if retry_at else FAILED
        self._update(job_id, state=state, error=(error or "")[:200], next_attempt_at=retry_at or "")

    def _update(self, job_id: str, *, state: str, error: str | None = None, next_attempt_at: str | None = None) -> None:
        assignments = ["state = ?", "updated_at = ?"]
        values: list[object] = [state, _iso(_now())]
        if error is not None:
            assignments.append("error = ?")
            values.append(error)
        if next_attempt_at is not None:
            assignments.append("next_attempt_at = ?")
            values.append(next_attempt_at)
        values.append(job_id)
        with self._connect() as connection:
            connection.execute(f"update asset_enrichment_jobs set {', '.join(assignments)} where job_id = ?", values)

    # -- 查询 -------------------------------------------------------------
    def get(self, job_id: str) -> EnrichmentJob:
        with self._connect() as connection:
            row = connection.execute("select * from asset_enrichment_jobs where job_id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(job_id)
        return self._row(row)

    def count_today(self, kind: str) -> int:
        """今天（UTC）已经真正调用过模型的任务数，用于日上限。"""
        start = _iso(_now().replace(hour=0, minute=0, second=0, microsecond=0))
        with self._connect() as connection:
            row = connection.execute(
                "select count(*) from asset_enrichment_jobs where kind = ? and created_at >= ? and state in (?, ?, ?)",
                (kind, start, *_ATTEMPTED_STATES),
            ).fetchone()
        return int(row[0]) if row else 0

    def count_for_asset(self, asset_id: str, kind: str) -> int:
        """单件作品在某个维度上已经尝试过几次（用于 3 次上限）。"""
        with self._connect() as connection:
            row = connection.execute(
                "select count(*) from asset_enrichment_jobs where asset_id = ? and kind = ? and state in (?, ?, ?)",
                (asset_id, kind, *_ATTEMPTED_STATES),
            ).fetchone()
        return int(row[0]) if row else 0

    def list_jobs(self, *, state: str | None = None, kind: str | None = None, limit: int = 100) -> list[EnrichmentJob]:
        clauses: list[str] = []
        values: list[object] = []
        if state:
            clauses.append("state = ?")
            values.append(state)
        if kind:
            clauses.append("kind = ?")
            values.append(kind)
        where = f"where {' and '.join(clauses)}" if clauses else ""
        values.append(max(0, int(limit)))
        with self._connect() as connection:
            rows = connection.execute(f"select * from asset_enrichment_jobs {where} order by created_at desc limit ?", values).fetchall()
        return [self._row(row) for row in rows]

    def stats(self) -> dict[str, object]:
        with self._connect() as connection:
            rows = connection.execute("select state, kind, count(*) from asset_enrichment_jobs group by state, kind").fetchall()
            last = connection.execute("select error from asset_enrichment_jobs where error <> '' order by updated_at desc limit 1").fetchone()
        by_state: dict[str, int] = {state: 0 for state in JOB_STATES}
        by_kind: dict[str, int] = {kind: 0 for kind in JOB_KINDS}
        for state, kind, count in rows:
            by_state[str(state)] = by_state.get(str(state), 0) + int(count)
            by_kind[str(kind)] = by_kind.get(str(kind), 0) + int(count)
        return {
            "total": sum(by_state.values()),
            "byState": by_state,
            "byKind": by_kind,
            "pendingJobs": by_state.get(QUEUED, 0) + by_state.get(RUNNING, 0),
            "failedJobs": by_state.get(FAILED, 0),
            "lastError": str(last["error"]) if last else "",
        }


class PostgresEnrichmentJobStore(EnrichmentJobStore):
    """PostgreSQL 版任务账本。

    继承 SQLite 版只为复用 ``_row`` / ``count_*`` 之外的行为约定；真正落库的
    方法在这里按 PG 方言重写（``%s`` 占位、``boolean`` 语义、``on conflict``）。
    """

    def __init__(self, database_url: str) -> None:
        self._database_url = database_url
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL enrichment ledger requires psycopg") from exc
        self._psycopg = psycopg
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""create table if not exists asset_enrichment_jobs (
                job_id text primary key, asset_id text not null, organization_id text not null,
                kind text not null, state text not null, attempts integer not null default 0,
                next_attempt_at text not null default '', error text not null default '',
                created_at text not null, updated_at text not null,
                force boolean not null default false
            )""")
            # 自愈：``force`` 是后加的列，存量库不会有。
            cursor.execute("alter table asset_enrichment_jobs add column if not exists force boolean not null default false")
            cursor.execute("create index if not exists asset_enrichment_jobs_state_idx on asset_enrichment_jobs (state, next_attempt_at)")
            cursor.execute("create index if not exists asset_enrichment_jobs_asset_idx on asset_enrichment_jobs (asset_id, kind)")

    def _connect(self):  # type: ignore[override]
        return self._psycopg.connect(self._database_url)

    @staticmethod
    def _pg_row(row) -> EnrichmentJob:
        return EnrichmentJob(
            job_id=str(row[0]), asset_id=str(row[1]), organization_id=str(row[2]),
            kind=str(row[3]), state=str(row[4]), attempts=int(row[5]),
            next_attempt_at=str(row[6] or ""), error=str(row[7] or ""),
            created_at=str(row[8]), updated_at=str(row[9]), force=bool(row[10]),
        )

    _COLUMNS = "job_id, asset_id, organization_id, kind, state, attempts, next_attempt_at, error, created_at, updated_at, force"

    def enqueue(self, asset_id: str, organization_id: str, kind: str, *, force: bool = False) -> tuple[EnrichmentJob, bool]:
        if kind not in JOB_KINDS:
            raise ValueError(f"unsupported enrichment kind: {kind}")
        now = _iso(_now())
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "select " + self._COLUMNS + " from asset_enrichment_jobs where asset_id = %s and kind = %s and state in (%s, %s) order by created_at desc limit 1",
                (asset_id, kind, QUEUED, RUNNING),
            )
            existing = cursor.fetchone()
            if existing is not None and (bool(existing[10]) or not force):
                return self._pg_row(existing), True
            job = EnrichmentJob(new_job_id(), asset_id, organization_id, kind, QUEUED, 0, "", "", now, now, force)
            cursor.execute(
                "insert into asset_enrichment_jobs (" + self._COLUMNS + ") values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (job.job_id, job.asset_id, job.organization_id, job.kind, job.state, job.attempts, job.next_attempt_at, job.error, job.created_at, job.updated_at, bool(force)),
            )
        return job, False

    def claim_next(self, now: str | None = None) -> EnrichmentJob | None:
        moment = now or _iso(_now())
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "select " + self._COLUMNS + " from asset_enrichment_jobs where state = %s and (next_attempt_at = '' or next_attempt_at <= %s) order by created_at limit 1",
                (QUEUED, moment),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            job_id = str(row[0])
            cursor.execute(
                "update asset_enrichment_jobs set state = %s, attempts = attempts + 1, updated_at = %s where job_id = %s and state = %s returning " + self._COLUMNS,
                (RUNNING, moment, job_id, QUEUED),
            )
            updated = cursor.fetchone()
        return self._pg_row(updated) if updated is not None else None

    def _update(self, job_id: str, *, state: str, error: str | None = None, next_attempt_at: str | None = None) -> None:
        assignments = ["state = %s", "updated_at = %s"]
        values: list[object] = [state, _iso(_now())]
        if error is not None:
            assignments.append("error = %s")
            values.append(error)
        if next_attempt_at is not None:
            assignments.append("next_attempt_at = %s")
            values.append(next_attempt_at)
        values.append(job_id)
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"update asset_enrichment_jobs set {', '.join(assignments)} where job_id = %s", values)

    def get(self, job_id: str) -> EnrichmentJob:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select " + self._COLUMNS + " from asset_enrichment_jobs where job_id = %s", (job_id,))
            row = cursor.fetchone()
        if row is None:
            raise KeyError(job_id)
        return self._pg_row(row)

    def count_today(self, kind: str) -> int:
        start = _iso(_now().replace(hour=0, minute=0, second=0, microsecond=0))
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "select count(*) from asset_enrichment_jobs where kind = %s and created_at >= %s and state in (%s, %s, %s)",
                (kind, start, *_ATTEMPTED_STATES),
            )
            row = cursor.fetchone()
        return int(row[0]) if row else 0

    def count_for_asset(self, asset_id: str, kind: str) -> int:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "select count(*) from asset_enrichment_jobs where asset_id = %s and kind = %s and state in (%s, %s, %s)",
                (asset_id, kind, *_ATTEMPTED_STATES),
            )
            row = cursor.fetchone()
        return int(row[0]) if row else 0

    def list_jobs(self, *, state: str | None = None, kind: str | None = None, limit: int = 100) -> list[EnrichmentJob]:
        clauses: list[str] = []
        values: list[object] = []
        if state:
            clauses.append("state = %s")
            values.append(state)
        if kind:
            clauses.append("kind = %s")
            values.append(kind)
        where = f"where {' and '.join(clauses)}" if clauses else ""
        values.append(max(0, int(limit)))
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select " + self._COLUMNS + f" from asset_enrichment_jobs {where} order by created_at desc limit %s", values)
            rows = cursor.fetchall()
        return [self._pg_row(row) for row in rows]

    def stats(self) -> dict[str, object]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select state, kind, count(*) from asset_enrichment_jobs group by state, kind")
            rows = cursor.fetchall()
            cursor.execute("select error from asset_enrichment_jobs where error <> '' order by updated_at desc limit 1")
            last = cursor.fetchone()
        by_state: dict[str, int] = {state: 0 for state in JOB_STATES}
        by_kind: dict[str, int] = {kind: 0 for kind in JOB_KINDS}
        for state, kind, count in rows:
            by_state[str(state)] = by_state.get(str(state), 0) + int(count)
            by_kind[str(kind)] = by_kind.get(str(kind), 0) + int(count)
        return {
            "total": sum(by_state.values()),
            "byState": by_state,
            "byKind": by_kind,
            "pendingJobs": by_state.get(QUEUED, 0) + by_state.get(RUNNING, 0),
            "failedJobs": by_state.get(FAILED, 0),
            "lastError": str(last[0]) if last else "",
        }
