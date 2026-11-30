"""六态任务状态机：``retrying`` 与 ``cancelled`` 的边界。

新增两态的用处只有一个：让「还能救的重试」和「主人不可用、主动止损」在页面上分得开。
所以断言只盯三件事 —— 重试中的任务还能被认领、取消的任务不能再被认领但可以人工重排、
取消不等于失败（孤儿预留清扫仍按应退处理）。
"""

from pathlib import Path

import pytest

from apps.api.app.media.jobs import CLAIMABLE_STATES, LIVE_STATES, JobState, MediaJobLedger, job_verdict


def _ledger(tmp_path: Path) -> MediaJobLedger:
    return MediaJobLedger(tmp_path / "jobs.db")


def test_retry_enters_retrying_and_stays_claimable(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    job = ledger.create("image", "student-001", organization_id="org-001", prompt="画一只猫")
    ledger.start(job.job_id)
    ledger.fail(job.job_id, "供应商超时")

    ledger.retry(job.job_id)

    retried = ledger.get(job.job_id)
    assert retried.state is JobState.RETRYING
    assert retried.state in CLAIMABLE_STATES
    # 到点就能被认领，否则重试的任务会永远停在 retrying
    assert [item.job_id for item in ledger.list_pending()] == [job.job_id]
    ledger.start(job.job_id)
    assert ledger.get(job.job_id).state is JobState.RUNNING


def test_cancelled_job_cannot_start_but_can_be_requeued(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    job = ledger.create("image", "student-001", organization_id="org-001", prompt="画一只猫")

    ledger.cancel(job.job_id, "账号已停用，任务已取消，积分已退回")

    assert ledger.get(job.job_id).state is JobState.CANCELLED
    with pytest.raises(ValueError):
        ledger.start(job.job_id)
    # 老师把账号恢复之后，点「重新排队」应该救得回来
    ledger.retry(job.job_id)
    assert ledger.get(job.job_id).state is JobState.RETRYING


def test_cancel_only_accepts_jobs_that_never_started(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    job = ledger.create("image", "student-001", organization_id="org-001", prompt="画一只猫")
    ledger.start(job.job_id)

    with pytest.raises(ValueError):
        ledger.cancel(job.job_id, "不该走到这里")


def test_cancelled_counts_as_failed_for_orphan_sweep(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    cancelled = ledger.create("image", "student-001", organization_id="org-001", prompt="画一只猫")
    ledger.cancel(cancelled.job_id, "账号已到期，任务已取消，积分已退回")
    pending = ledger.create("image", "student-002", organization_id="org-001", prompt="画一只狗")

    # 取消的任务明说了「拿不到成品」，预留该退就退
    assert job_verdict(ledger, cancelled.job_id) == "failed"
    # 还活着的任务一律不碰：掐断一个正在跑的任务等于白送一次生成
    assert job_verdict(ledger, pending.job_id) == "live"
    assert pending.job_id in {job.job_id for job in ledger.list_pending()}


def test_live_states_are_the_three_in_flight_ones() -> None:
    assert LIVE_STATES == {JobState.QUEUED, JobState.RETRYING, JobState.RUNNING}
    assert CLAIMABLE_STATES == {JobState.QUEUED, JobState.RETRYING}
