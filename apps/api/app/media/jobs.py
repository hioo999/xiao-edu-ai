from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

if TYPE_CHECKING:
    from ..usage.service import JobVerdict


# Media reserves credits under two ids per job: ``job-<hex>`` for the per
# capability quota and ``job-<hex>-credits`` for the credit balance. Both map
# back to the same job row. This naming convention lives here on purpose — the
# usage ledger only ever sees the verdict strings, never the pattern.
CREDIT_RESERVATION_SUFFIX = "-credits"


def reservation_job_id(reservation_id: str) -> str | None:
    """Return the job id behind ``reservation_id``, or ``None`` if it is not ours.

    Accepts ``job-<hex>`` and ``job-<hex>-credits``. Anything else (``text-*``,
    ``agent-*``, a future prefix) is not a media reservation, and saying so is
    what keeps the start-up sweep from guessing.
    """
    if not reservation_id.startswith("job-"):
        return None
    body = reservation_id[len("job-") :]
    if body.endswith(CREDIT_RESERVATION_SUFFIX):
        body = body[: -len(CREDIT_RESERVATION_SUFFIX)]
    if not body or any(character not in "0123456789abcdef" for character in body):
        return None
    return f"job-{body}"


def job_verdict(ledger: MediaJobLedger, reservation_id: str) -> JobVerdict:
    """Report what happened to the job behind one reservation.

    Used as the ``job_state_for`` callback of ``sweep_orphan_reservations``:
    ``no_job`` for foreign ids, ``missing`` when the job row is gone, otherwise
    the state collapsed into ``succeeded`` / ``failed`` / ``live``.
    """
    job_id = reservation_job_id(reservation_id)
    if job_id is None:
        return "no_job"
    try:
        job = ledger.get(job_id)
    except KeyError:
        return "missing"
    if job.state is JobState.SUCCEEDED:
        return "succeeded"
    # 取消也按 failed 处理：预留该退就退。取消路径已经退过一次，
    # release_orphan_reservation 对不存在的预留是幂等的，再扫一遍不会多退。
    if job.state in {JobState.FAILED, JobState.CANCELLED}:
        return "failed"
    return "live"


class JobState(StrEnum):
    """任务状态。

    ``RETRYING`` 与 ``CANCELLED`` 是后补的两态，语义差别必须留着：
    - ``RETRYING``：失败过、等下一次自动重试，**仍可被 worker 认领**，
      和 ``QUEUED`` 的唯一区别是「不是第一次排队」，页面上要能看出来在重试。
    - ``CANCELLED``：主人被停用/到期、或人工取消，积分已退回。它不再重试，
      也不该显示成「失败」——失败意味着系统出错，取消是主动止损。
    """

    QUEUED = "queued"
    RETRYING = "retrying"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


# 单一来源：凡是「能不能被认领」「算不算还在进行」都从这里取，
# 不要在 SQL 和 Python 里各写一遍 —— 那正是旧代码最容易漂移的地方。
CLAIMABLE_STATES = frozenset({JobState.QUEUED, JobState.RETRYING})
LIVE_STATES = frozenset({JobState.QUEUED, JobState.RETRYING, JobState.RUNNING})


@dataclass
class MediaJob:
    job_id: str
    kind: str
    owner_user_id: str
    organization_id: str = ""
    prompt: str = ""
    project_id: str | None = None
    reference_image_url: str | None = None
    provider_id: str | None = None
    state: JobState = JobState.QUEUED
    error: str | None = None
    asset_id: str | None = None
    external_task_id: str | None = None
    attempts: int = 0
    progress: int = 0
    next_attempt_at: str | None = None
    started_at: str | None = None
    last_heartbeat_at: str | None = None
    title: str = ""
    lyrics: str = ""
    duration_seconds: int | None = None
    aspect_ratio: str | None = None
    video_duration_seconds: int | None = None


class MediaJobLedger:
    """Durable queue metadata; a worker owns actual provider invocation."""

    def __init__(self, storage_path: str | Path | None = None) -> None:
        self._jobs: dict[str, MediaJob] = {}
        self._storage_path = Path(storage_path) if storage_path else None
        if self._storage_path:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize_storage()
            self._load_storage()

    def _connect(self) -> sqlite3.Connection:
        if not self._storage_path:
            raise RuntimeError("media persistence is not configured")
        connection = sqlite3.connect(self._storage_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize_storage(self) -> None:
        with self._connect() as connection:
            connection.execute("""
                create table if not exists media_jobs (
                    job_id text primary key, kind text not null, owner_user_id text not null,
                    organization_id text not null, prompt text not null, project_id text,
                    reference_image_url text,
                    provider_id text, state text not null, error text, asset_id text,
                    external_task_id text, attempts integer not null, progress integer not null,
                    next_attempt_at text, started_at text, last_heartbeat_at text
                )
            """)
            connection.execute("create table if not exists media_dead_letters (job_id text primary key, error text not null, created_at text not null)")
            connection.execute("create table if not exists media_worker_heartbeat (worker_id text primary key, last_heartbeat_at text not null)")
            columns = {row[1] for row in connection.execute("pragma table_info(media_jobs)").fetchall()}
            if "external_task_id" not in columns:
                connection.execute("alter table media_jobs add column external_task_id text")
            if "reference_image_url" not in columns:
                connection.execute("alter table media_jobs add column reference_image_url text")
            if "next_attempt_at" not in columns:
                connection.execute("alter table media_jobs add column next_attempt_at text")
            if "started_at" not in columns:
                connection.execute("alter table media_jobs add column started_at text")
            if "last_heartbeat_at" not in columns:
                connection.execute("alter table media_jobs add column last_heartbeat_at text")
            if "title" not in columns:
                connection.execute("alter table media_jobs add column title text not null default ''")
            if "lyrics" not in columns:
                connection.execute("alter table media_jobs add column lyrics text not null default ''")
            if "duration_seconds" not in columns:
                connection.execute("alter table media_jobs add column duration_seconds integer")
            if "aspect_ratio" not in columns:
                connection.execute("alter table media_jobs add column aspect_ratio text")
            if "video_duration_seconds" not in columns:
                connection.execute("alter table media_jobs add column video_duration_seconds integer")

    def _load_storage(self) -> None:
        with self._connect() as connection:
            rows = connection.execute("select * from media_jobs").fetchall()
        for row in rows:
            job = MediaJob(job_id=row["job_id"], kind=row["kind"], owner_user_id=row["owner_user_id"], organization_id=row["organization_id"], prompt=row["prompt"], project_id=row["project_id"], reference_image_url=row["reference_image_url"], provider_id=row["provider_id"], state=JobState(row["state"]), error=row["error"], asset_id=row["asset_id"], external_task_id=row["external_task_id"], attempts=row["attempts"], progress=row["progress"], next_attempt_at=row["next_attempt_at"], started_at=row["started_at"], last_heartbeat_at=row["last_heartbeat_at"], title=row["title"], lyrics=row["lyrics"], duration_seconds=row["duration_seconds"], aspect_ratio=row["aspect_ratio"], video_duration_seconds=row["video_duration_seconds"])
            self._jobs[job.job_id] = job

    def _persist(self, job: MediaJob) -> None:
        if not self._storage_path:
            return
        with self._connect() as connection:
            connection.execute("""
                insert into media_jobs (job_id, kind, owner_user_id, organization_id, prompt, project_id, reference_image_url, provider_id, state, error, asset_id, external_task_id, attempts, progress, next_attempt_at, started_at, last_heartbeat_at, title, lyrics, duration_seconds, aspect_ratio, video_duration_seconds)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                on conflict(job_id) do update set kind=excluded.kind, owner_user_id=excluded.owner_user_id, organization_id=excluded.organization_id, prompt=excluded.prompt, project_id=excluded.project_id, reference_image_url=excluded.reference_image_url, provider_id=excluded.provider_id, state=excluded.state, error=excluded.error, asset_id=excluded.asset_id, external_task_id=excluded.external_task_id, attempts=excluded.attempts, progress=excluded.progress, next_attempt_at=excluded.next_attempt_at, started_at=excluded.started_at, last_heartbeat_at=excluded.last_heartbeat_at, title=excluded.title, lyrics=excluded.lyrics, duration_seconds=excluded.duration_seconds, aspect_ratio=excluded.aspect_ratio, video_duration_seconds=excluded.video_duration_seconds
            """, (job.job_id, job.kind, job.owner_user_id, job.organization_id, job.prompt, job.project_id, job.reference_image_url, job.provider_id, job.state.value, job.error, job.asset_id, job.external_task_id, job.attempts, job.progress, job.next_attempt_at, job.started_at, job.last_heartbeat_at, job.title, job.lyrics, job.duration_seconds, job.aspect_ratio, job.video_duration_seconds))

    def create(self, kind: str, owner_user_id: str, *, organization_id: str = "", prompt: str = "", project_id: str | None = None, reference_image_url: str | None = None, provider_id: str | None = None, title: str = "", lyrics: str = "", aspect_ratio: str | None = None, video_duration_seconds: int | None = None, job_id: str | None = None) -> MediaJob:
        # ``job_id`` 只在幂等请求里由客户端 key 派生：同一个 key 必须落到同一个
        # 编号上，重复请求才查得到原任务、账本预留才复用同一个 id。
        job = MediaJob(job_id=job_id or f"job-{uuid.uuid4().hex[:12]}", kind=kind, owner_user_id=owner_user_id, organization_id=organization_id, prompt=prompt, project_id=project_id, reference_image_url=reference_image_url, provider_id=provider_id, title=title, lyrics=lyrics, aspect_ratio=aspect_ratio, video_duration_seconds=video_duration_seconds)
        self._jobs[job.job_id] = job
        self._persist(job)
        return job

    def _refresh_from_storage(self) -> None:
        if self._storage_path:
            self._load_storage()

    def get(self, job_id: str) -> MediaJob:
        self._refresh_from_storage()
        return self._jobs[job_id]

    def list_for_owner(self, owner_user_id: str, organization_id: str) -> list[MediaJob]:
        self._refresh_from_storage()
        return [job for job in self._jobs.values() if job.owner_user_id == owner_user_id and job.organization_id == organization_id]

    def list_for_organization(self, organization_id: str, *, state: JobState | None = None, kind: str | None = None) -> list[MediaJob]:
        self._refresh_from_storage()
        jobs = [job for job in self._jobs.values() if job.organization_id == organization_id and (state is None or job.state is state) and (kind is None or job.kind == kind)]
        return sorted(jobs, key=lambda job: job.job_id, reverse=True)

    def list_pending(self) -> list[MediaJob]:
        self._refresh_from_storage()
        now = datetime.now(timezone.utc)
        return [job for job in self._jobs.values() if job.state in LIVE_STATES and (job.next_attempt_at is None or datetime.fromisoformat(job.next_attempt_at) <= now)]

    def assign_provider(self, job_id: str, provider_id: str) -> None:
        job = self.get(job_id)
        job.provider_id = provider_id
        self._persist(job)

    def set_external_task(self, job_id: str, external_task_id: str) -> None:
        job = self.get(job_id)
        job.external_task_id = external_task_id
        self._persist(job)

    def set_media_metadata(self, job_id: str, *, lyrics: str = "", duration_seconds: int | None = None) -> None:
        job = self.get(job_id)
        job.lyrics = lyrics
        job.duration_seconds = duration_seconds
        self._persist(job)

    def start(self, job_id: str) -> None:
        job = self.get(job_id)
        # 报错文案保持原样：worker 靠这句字符串区分「被别人抢走了」和真失败。
        if job.state not in CLAIMABLE_STATES:
            raise ValueError("only queued jobs can start")
        now = datetime.now(timezone.utc).isoformat()
        job.state, job.attempts, job.progress = JobState.RUNNING, job.attempts + 1, max(job.progress, 5)
        job.started_at = now
        job.last_heartbeat_at = now
        self._persist(job)

    def update_progress(self, job_id: str, progress: int) -> None:
        job = self.get(job_id)
        if job.state is not JobState.RUNNING:
            raise ValueError("only running jobs can update progress")
        job.progress = max(0, min(99, progress))
        job.last_heartbeat_at = datetime.now(timezone.utc).isoformat()
        self._persist(job)

    def recover_stale_running(self, timeout_seconds: int) -> list[str]:
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=max(1, timeout_seconds))
        recovered: list[str] = []
        for job in self._jobs.values():
            if job.state is not JobState.RUNNING:
                continue
            heartbeat = job.last_heartbeat_at or job.started_at
            if heartbeat and datetime.fromisoformat(heartbeat) <= cutoff:
                job.state = JobState.FAILED
                job.error = "worker heartbeat timeout"
                self._persist(job)
                recovered.append(job.job_id)
        return recovered

    def succeed(self, job_id: str, *, asset_id: str) -> None:
        job = self.get(job_id)
        if job.state is not JobState.RUNNING:
            raise ValueError("only running jobs can succeed")
        job.state, job.asset_id, job.progress = JobState.SUCCEEDED, asset_id, 100
        self._persist(job)

    def fail(self, job_id: str, error: str) -> None:
        job = self.get(job_id)
        if job.state is not JobState.RUNNING:
            raise ValueError("only running jobs can fail")
        job.state, job.error = JobState.FAILED, error
        self._persist(job)

    def fail_after_queue(self, job_id: str, error: str) -> None:
        job = self.get(job_id)
        if job.state not in CLAIMABLE_STATES:
            raise ValueError("only queued jobs can fail before start")
        job.state, job.error = JobState.FAILED, error
        self._persist(job)

    def cancel(self, job_id: str, error: str) -> None:
        """还没交给供应商的任务，主动停下。与 ``fail_after_queue`` 的区别只在语义：
        取消是「人不能用了，别再花时间」，失败是「这次出错了」；页面上要分开显示。"""
        job = self.get(job_id)
        if job.state not in CLAIMABLE_STATES:
            raise ValueError("only queued jobs can cancel")
        job.state, job.error = JobState.CANCELLED, error
        job.next_attempt_at = None
        self._persist(job)

    def retry(self, job_id: str, *, delay_seconds: int = 0) -> None:
        job = self.get(job_id)
        if job.state not in {JobState.FAILED, JobState.CANCELLED}:
            raise ValueError("only failed jobs can retry")
        # 置 RETRYING 而不是 QUEUED：管理端要能分辨「第一次排队」和「重试中」。
        job.state, job.error, job.progress = JobState.RETRYING, None, 0
        job.next_attempt_at = (datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)).isoformat() if delay_seconds else None
        self._persist(job)

    def mark_dead_letter(self, job_id: str, error: str) -> None:
        if not self._storage_path:
            return
        with self._connect() as connection:
            connection.execute("insert into media_dead_letters (job_id, error, created_at) values (?, ?, ?) on conflict(job_id) do update set error=excluded.error, created_at=excluded.created_at", (job_id, error[:500], datetime.now(timezone.utc).isoformat()))

    def list_dead_letters(self, limit: int = 100) -> list[dict[str, str]]:
        if not self._storage_path:
            return []
        with self._connect() as connection:
            rows = connection.execute("select job_id, error from media_dead_letters order by created_at desc limit ?", (max(0, limit),)).fetchall()
        return [{"jobId": row["job_id"], "error": row["error"]} for row in rows]

    def retry_dead_letter(self, job_id: str) -> bool:
        if not self._storage_path:
            return False
        with self._connect() as connection:
            cursor = connection.execute("delete from media_dead_letters where job_id = ?", (job_id,))
            deleted = cursor.rowcount
        if not deleted:
            return False
        try:
            self.retry(job_id)
        except (KeyError, ValueError):
            return False
        return True

    def clear_dead_letters(self) -> int:
        if not self._storage_path:
            return 0
        with self._connect() as connection:
            return connection.execute("delete from media_dead_letters").rowcount

    def heartbeat(self, worker_id: str = "default") -> None:
        if not self._storage_path:
            return
        with self._connect() as connection:
            connection.execute("insert into media_worker_heartbeat (worker_id, last_heartbeat_at) values (?, ?) on conflict(worker_id) do update set last_heartbeat_at=excluded.last_heartbeat_at", (worker_id, datetime.now(timezone.utc).isoformat()))

    def worker_status(self, worker_id: str = "default", heartbeat_window_seconds: int = 90) -> dict[str, object]:
        if not self._storage_path:
            return {"queueDepth": 0, "deadLetterDepth": 0, "workerReady": False, "lastHeartbeat": None}
        with self._connect() as connection:
            row = connection.execute("select last_heartbeat_at from media_worker_heartbeat where worker_id = ?", (worker_id,)).fetchone()
            pending = connection.execute(f"select count(*) from media_jobs where state in ({','.join('?' for _ in LIVE_STATES)})", tuple(state.value for state in LIVE_STATES)).fetchone()[0]
            dead = connection.execute("select count(*) from media_dead_letters").fetchone()[0]
        last_heartbeat = row["last_heartbeat_at"] if row else None
        ready = False
        if last_heartbeat:
            try:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(last_heartbeat)).total_seconds()
                ready = age <= heartbeat_window_seconds
            except ValueError:
                ready = False
        return {"queueDepth": pending, "deadLetterDepth": dead, "workerReady": ready, "lastHeartbeat": last_heartbeat}


class PostgresMediaJobLedger(MediaJobLedger):
    """Shared PostgreSQL media queue metadata for horizontally scaled workers."""

    def __init__(self, database_url: str) -> None:
        self._jobs = {}
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL media jobs require psycopg") from exc
        self._psycopg = psycopg
        self._database_url = database_url
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""create table if not exists media_jobs (
                job_id text primary key, kind text not null, owner_user_id text not null, organization_id text not null,
                prompt text not null, project_id text, reference_image_url text, provider_id text, state text not null,
                error text, asset_id text, external_task_id text, attempts integer not null, progress integer not null,
                next_attempt_at timestamptz, started_at timestamptz, last_heartbeat_at timestamptz)""")
            cursor.execute("alter table media_jobs add column if not exists next_attempt_at timestamptz")
            cursor.execute("alter table media_jobs add column if not exists started_at timestamptz")
            cursor.execute("alter table media_jobs add column if not exists last_heartbeat_at timestamptz")
            cursor.execute("alter table media_jobs add column if not exists title text not null default ''")
            cursor.execute("alter table media_jobs add column if not exists lyrics text not null default ''")
            cursor.execute("alter table media_jobs add column if not exists duration_seconds integer")
            cursor.execute("alter table media_jobs add column if not exists aspect_ratio text")
            cursor.execute("alter table media_jobs add column if not exists video_duration_seconds integer")
            cursor.execute("create index if not exists media_jobs_pending_idx on media_jobs (state, job_id)")
            cursor.execute("create table if not exists media_dead_letters (job_id text primary key, error text not null, created_at timestamptz not null)")
            cursor.execute("create table if not exists media_worker_heartbeat (worker_id text primary key, last_heartbeat_at timestamptz not null)")

    def _connect(self):
        return self._psycopg.connect(self._database_url)

    @staticmethod
    def _job(row) -> MediaJob:
        def as_iso(value):
            return value.isoformat() if hasattr(value, "isoformat") else value

        next_attempt_at = as_iso(row[14])
        started_at = as_iso(row[15])
        last_heartbeat_at = as_iso(row[16])
        return MediaJob(row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7], JobState(row[8]), row[9], row[10], row[11], row[12], row[13], next_attempt_at, started_at, last_heartbeat_at, row[17], row[18], row[19], row[20], row[21])

    def _persist(self, job: MediaJob) -> None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""insert into media_jobs (job_id, kind, owner_user_id, organization_id, prompt, project_id, reference_image_url, provider_id, state, error, asset_id, external_task_id, attempts, progress, next_attempt_at, started_at, last_heartbeat_at, title, lyrics, duration_seconds, aspect_ratio, video_duration_seconds) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                on conflict(job_id) do update set kind=excluded.kind, owner_user_id=excluded.owner_user_id, organization_id=excluded.organization_id, prompt=excluded.prompt, project_id=excluded.project_id, reference_image_url=excluded.reference_image_url, provider_id=excluded.provider_id, state=excluded.state, error=excluded.error, asset_id=excluded.asset_id, external_task_id=excluded.external_task_id, attempts=excluded.attempts, progress=excluded.progress, next_attempt_at=excluded.next_attempt_at, started_at=excluded.started_at, last_heartbeat_at=excluded.last_heartbeat_at, title=excluded.title, lyrics=excluded.lyrics, duration_seconds=excluded.duration_seconds, aspect_ratio=excluded.aspect_ratio, video_duration_seconds=excluded.video_duration_seconds""", (job.job_id, job.kind, job.owner_user_id, job.organization_id, job.prompt, job.project_id, job.reference_image_url, job.provider_id, job.state.value, job.error, job.asset_id, job.external_task_id, job.attempts, job.progress, job.next_attempt_at, job.started_at, job.last_heartbeat_at, job.title, job.lyrics, job.duration_seconds, job.aspect_ratio, job.video_duration_seconds))

    def get(self, job_id: str) -> MediaJob:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select * from media_jobs where job_id = %s", (job_id,))
            row = cursor.fetchone()
        if row is None:
            raise KeyError(job_id)
        return self._job(row)

    def start(self, job_id: str) -> None:
        """Atomically claim a claimable job so only one worker submits it."""
        states = tuple(state.value for state in CLAIMABLE_STATES)
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"""update media_jobs set state = %s, attempts = attempts + 1,
                progress = greatest(progress, 5), started_at = now(), last_heartbeat_at = now()
                where job_id = %s and state in ({','.join('%s' for _ in states)}) returning job_id""", (JobState.RUNNING.value, job_id, *states))
            if cursor.fetchone() is None:
                raise ValueError("only queued jobs can start")

    def recover_stale_running(self, timeout_seconds: int) -> list[str]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""update media_jobs set state = %s, error = %s
                where state = %s and coalesce(last_heartbeat_at, started_at) < now() - (%s * interval '1 second')
                returning job_id""", (JobState.FAILED.value, "worker heartbeat timeout", JobState.RUNNING.value, max(1, timeout_seconds)))
            return [row[0] for row in cursor.fetchall()]

    def list_for_owner(self, owner_user_id: str, organization_id: str) -> list[MediaJob]:
        return self._list("owner_user_id = %s and organization_id = %s", (owner_user_id, organization_id))

    def list_for_organization(self, organization_id: str, *, state: JobState | None = None, kind: str | None = None) -> list[MediaJob]:
        clauses, values = ["organization_id = %s"], [organization_id]
        if state: clauses.append("state = %s"); values.append(state.value)
        if kind: clauses.append("kind = %s"); values.append(kind)
        return self._list(" and ".join(clauses), tuple(values))

    def list_pending(self) -> list[MediaJob]:
        states = tuple(state.value for state in LIVE_STATES)
        return self._list(f"state in ({','.join('%s' for _ in states)}) and (next_attempt_at is null or next_attempt_at <= now())", states)

    def _list(self, clause: str, values: tuple[object, ...]) -> list[MediaJob]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"select * from media_jobs where {clause} order by job_id desc", values)
            return [self._job(row) for row in cursor.fetchall()]

    def mark_dead_letter(self, job_id: str, error: str) -> None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("insert into media_dead_letters (job_id, error, created_at) values (%s, %s, now()) on conflict(job_id) do update set error=excluded.error, created_at=excluded.created_at", (job_id, error[:500]))

    def list_dead_letters(self, limit: int = 100) -> list[dict[str, str]]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select job_id, error from media_dead_letters order by created_at desc limit %s", (max(0, limit),))
            return [{"jobId": row[0], "error": row[1]} for row in cursor.fetchall()]

    def retry_dead_letter(self, job_id: str) -> bool:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("delete from media_dead_letters where job_id = %s", (job_id,))
            deleted = cursor.rowcount
        if not deleted:
            return False
        try:
            self.retry(job_id)
        except (KeyError, ValueError):
            return False
        return True

    def clear_dead_letters(self) -> int:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("delete from media_dead_letters")
            return cursor.rowcount

    def heartbeat(self, worker_id: str = "default") -> None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("insert into media_worker_heartbeat (worker_id, last_heartbeat_at) values (%s, now()) on conflict(worker_id) do update set last_heartbeat_at=excluded.last_heartbeat_at", (worker_id,))

    def worker_status(self, worker_id: str = "default", heartbeat_window_seconds: int = 90) -> dict[str, object]:
        def as_iso(value):
            return value.isoformat() if hasattr(value, "isoformat") else value

        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select last_heartbeat_at from media_worker_heartbeat where worker_id = %s", (worker_id,))
            row = cursor.fetchone()
            states = tuple(state.value for state in LIVE_STATES)
            cursor.execute(f"select count(*) from media_jobs where state in ({','.join('%s' for _ in states)})", states)
            pending = cursor.fetchone()[0]
            cursor.execute("select count(*) from media_dead_letters")
            dead = cursor.fetchone()[0]
        last_heartbeat = as_iso(row[0]) if row and row[0] is not None else None
        ready = False
        if last_heartbeat:
            try:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(last_heartbeat)).total_seconds()
                ready = age <= heartbeat_window_seconds
            except ValueError:
                ready = False
        return {"queueDepth": pending, "deadLetterDepth": dead, "workerReady": ready, "lastHeartbeat": last_heartbeat}
