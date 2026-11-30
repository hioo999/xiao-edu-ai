"""账号停用/到期后，排队中的生成任务必须停下，且积分退回。

背景：worker 是唯一真正执行任务的进程。后台停用一个学生只是改了
``platform_users`` 的一行，队列根本不知道；不看这行的话，任务会照常跑完、
照常扣积分，而人已经登不进来 —— 学生花了积分，拿到一件自己打不开的作品。
"""

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from apps.api.app.media.account_gate import ACTIVE, INACTIVE, REASON_DISABLED, REASON_EXPIRED, UNKNOWN, MediaOwnerGate
from apps.api.app.media.gateway import MediaGenerationResult
from apps.api.app.media.jobs import JobState, MediaJobLedger
from apps.api.app.media.worker import MediaGenerationWorker
from apps.api.app.models.registry import ModelCapability, ModelProvider, ProviderRegistry, SecretVault
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.usage.service import UsageLedger


KEY = b"azM6hQeWYBhU6oFFUAhzwSctltmU3TdoQ-lxYj-2OCQ="


class FakeMediaGateway:
    def submit(self, provider: ModelProvider, job):
        return MediaGenerationResult(state="succeeded", preview_url="https://cdn.example.test/cat.png")


class BrokenGateway:
    def submit(self, provider: ModelProvider, job):
        raise AssertionError("账号已不可用，这个任务根本不该被提交")


class StillGeneratingGateway:
    """供应商那边还在跑：poll 只回报进度，不返回成品。"""

    def submit(self, provider: ModelProvider, job):
        raise AssertionError("已经在跑的任务不该被重新提交")

    def poll(self, provider: ModelProvider, external_task_id: str):
        return MediaGenerationResult(state="running", external_task_id=external_task_id)


def _seed_database(tmp_path):
    path = tmp_path / "platform.db"
    with sqlite3.connect(path) as connection:
        connection.execute("""create table platform_users (
            username text primary key, user_id text not null, organization_id text not null,
            role text not null, password_hash text not null, enabled integer not null default 1,
            expires_at text, class_id text)""")
    return path


def _seed_user(database, user_id: str, *, enabled: int = 1, expires_at: str | None = None) -> None:
    with sqlite3.connect(database) as connection:
        connection.execute(
            "insert or replace into platform_users values (?, ?, 'org-001', 'student', 'x', ?, ?, null)",
            (user_id, user_id, enabled, expires_at),
        )


def _usage(database) -> UsageLedger:
    usage = UsageLedger({}, str(database))
    usage.set_limit("student", "student-001", "credits", 100)
    usage.set_limit("student", "student-002", "credits", 100)
    return usage


def _reserve_for(usage: UsageLedger, job_id: str) -> None:
    """Same two reservations the API takes: per-capability + credits."""
    usage.reserve("student", "student-001", "credits", 8, reservation_id=f"{job_id}-credits")


def _worker(database, ledger, usage, gateway=None, *, gate: bool = True) -> MediaGenerationWorker:
    registry = ProviderRegistry(SecretVault(KEY))
    registry.register(ModelProvider("doubao-image", "org-001", ModelCapability.IMAGE, "domestic", 1, "secret", provider_kind="doubao", model_id="doubao-seedream", base_url="https://ark.cn-beijing.volces.com/api/v3"))
    return MediaGenerationWorker(
        ledger,
        registry,
        CreativeAssetCatalog(),
        gateway or FakeMediaGateway(),
        usage=usage,
        owner_gate=MediaOwnerGate(storage_path=database) if gate else None,
    )


def test_gate_reports_disabled_and_expired_accounts(tmp_path) -> None:
    database = _seed_database(tmp_path)
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    _seed_user(database, "student-off", enabled=0)
    _seed_user(database, "student-old", expires_at=past)
    _seed_user(database, "student-ok", expires_at=future)

    gate = MediaOwnerGate(storage_path=database)

    assert gate.status("student-off") == INACTIVE
    assert gate.status("student-old") == INACTIVE
    assert gate.status("student-ok") == ACTIVE
    # 查不到的人不能当成「被停用」：库被清空不等于全网封号
    assert gate.status("student-ghost") == UNKNOWN
    assert gate.verdicts([]) == {}


def test_gate_without_identity_table_says_nothing(tmp_path) -> None:
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    assert MediaOwnerGate(storage_path=empty).status("student-001") == UNKNOWN


def test_queued_job_of_disabled_student_is_cancelled_with_credits_returned(tmp_path) -> None:
    database = _seed_database(tmp_path)
    _seed_user(database, "student-001", enabled=0)
    ledger = MediaJobLedger(database)
    usage = _usage(database)
    job = ledger.create("image", "student-001", organization_id="org-001", prompt="太空小猫")
    _reserve_for(usage, job.job_id)

    processed = _worker(database, ledger, usage, BrokenGateway()).process_once()

    # 任务没有交给供应商
    assert processed == 0
    cancelled = ledger.get(job.job_id)
    # 状态是「已取消」而不是「失败」：账号不可用是主动止损，不是系统故障。
    assert cancelled.state is JobState.CANCELLED
    assert cancelled.error == REASON_DISABLED
    # 预留全部退回，学生下个月还能用这笔积分
    assert usage.list_reservations() == []


def test_queued_job_of_expired_student_is_cancelled(tmp_path) -> None:
    database = _seed_database(tmp_path)
    _seed_user(database, "student-001", expires_at=(datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat())
    ledger = MediaJobLedger(database)
    usage = _usage(database)
    job = ledger.create("image", "student-001", organization_id="org-001", prompt="太空小猫")
    _reserve_for(usage, job.job_id)

    _worker(database, ledger, usage, BrokenGateway()).process_once()

    assert ledger.get(job.job_id).error == REASON_EXPIRED
    assert ledger.get(job.job_id).state is JobState.CANCELLED
    assert usage.list_reservations() == []


def test_active_student_still_gets_the_work(tmp_path) -> None:
    database = _seed_database(tmp_path)
    _seed_user(database, "student-001")
    ledger = MediaJobLedger(database)
    usage = _usage(database)
    job = ledger.create("image", "student-001", organization_id="org-001", prompt="太空小猫")
    _reserve_for(usage, job.job_id)

    processed = _worker(database, ledger, usage).process_once()

    assert processed == 1
    assert ledger.get(job.job_id).state is JobState.SUCCEEDED
    # 成功即结算，预留变成实扣
    assert usage.list_reservations() == []


def test_unknown_owner_is_left_alone(tmp_path) -> None:
    """查不到账号（历史任务、库迁移中间态）不能当成停用，否则会清空队列。"""
    database = _seed_database(tmp_path)
    ledger = MediaJobLedger(database)
    usage = _usage(database)
    job = ledger.create("image", "student-ghost", organization_id="org-001", prompt="太空小猫")

    processed = _worker(database, ledger, usage).process_once()

    assert processed == 1
    assert ledger.get(job.job_id).state is JobState.SUCCEEDED


def test_running_job_is_not_cut_off(tmp_path) -> None:
    """已经交给供应商的任务不掐：钱花了，掐断是双输，跑完仍归学生。"""
    database = _seed_database(tmp_path)
    _seed_user(database, "student-001", enabled=0)
    ledger = MediaJobLedger(database)
    usage = _usage(database)
    job = ledger.create("image", "student-001", organization_id="org-001", prompt="太空小猫")
    ledger.assign_provider(job.job_id, "doubao-image")
    ledger.start(job.job_id)
    ledger.set_external_task(job.job_id, "task-external-1")

    _worker(database, ledger, usage, StillGeneratingGateway()).process_once()

    polled = ledger.get(job.job_id)
    assert polled.state is JobState.RUNNING
    assert polled.external_task_id == "task-external-1"


def test_gate_failure_does_not_sweep_the_queue(tmp_path) -> None:
    """数据库抖一下就把所有人的任务清掉，比晚几秒停用糟糕得多。"""

    class ExplodingGate:
        def verdicts(self, user_ids):
            raise RuntimeError("database is locked")

    database = _seed_database(tmp_path)
    ledger = MediaJobLedger(database)
    usage = _usage(database)
    job = ledger.create("image", "student-001", organization_id="org-001", prompt="太空小猫")
    _reserve_for(usage, job.job_id)
    worker = _worker(database, ledger, usage, gate=False)
    worker._owner_gate = ExplodingGate()

    processed = worker.process_once()

    assert processed == 1
    assert ledger.get(job.job_id).state is JobState.SUCCEEDED


def test_worker_entry_configures_logging() -> None:
    """main() 必须先配日志，否则容器日志是空的（INFO 全丢）。

    main() 是死循环，没法直接调用，所以这条只能查源码：没有
    ``configure_structured_logging()`` 时，生产上「取消了哪条任务」查不到任何痕迹。
    """
    import inspect

    from apps.api.app.media import worker as worker_module

    source = inspect.getsource(worker_module.main)
    assert "configure_structured_logging()" in source
    assert source.index("configure_structured_logging()") < source.index("build_worker()")
