"""启动清理：进程崩溃留下的预留必须能被收敛掉。

每个用例都断言库里的最终状态（而不是只看函数返回值），因为「函数说自己释放了
几笔」和「库里那行真的没了」是两件事。
"""

import sqlite3

from apps.api.app.media.jobs import MediaJobLedger, job_verdict
from apps.api.app.usage.service import UsageLedger, sweep_orphan_reservations


def ledger_at(path) -> UsageLedger:
    ledger = UsageLedger({}, path)
    ledger.set_limit("student", "student-1", "credits", 100)
    return ledger


def media_at(path) -> MediaJobLedger:
    return MediaJobLedger(path)


def reread(path) -> UsageLedger:
    """Reopen the ledger: proves the state below is what actually hit the disk."""
    return UsageLedger({}, path)


def reservation_rows(path) -> list[tuple]:
    with sqlite3.connect(path) as connection:
        return connection.execute("select reservation_id, scope, scope_id, metric, amount, created_at from usage_reservations").fetchall()


def entries_of(ledger: UsageLedger, kind: str | None = None):
    return [entry for entry in ledger.list_entries(scope="student", scope_id="student-1", metric="credits", limit=500) if kind is None or entry.kind == kind]


def test_reservation_without_a_job_is_released_with_a_zero_amount_audit_line(tmp_path) -> None:
    usage_path = tmp_path / "usage.db"
    usage = ledger_at(usage_path)
    media = media_at(tmp_path / "media.db")
    usage.reserve("student", "student-1", "credits", 11, reservation_id="text-0123456789abcdef0123456789abcdef")

    counts = sweep_orphan_reservations(usage, job_state_for=lambda reservation_id: job_verdict(media, reservation_id))

    assert counts["released"] == 1
    assert counts["released_amount"] == 11
    assert counts["finalized"] == 0
    assert counts["kept"] == 0
    assert counts["skipped"] == 0
    # 库里：预留没了
    assert reservation_rows(usage_path) == []
    # 库里：多一条 amount=0 的 release 流水
    reopened = reread(usage_path)
    releases = entries_of(reopened, "release")
    assert len(releases) == 1
    assert releases[0].amount == 0
    assert releases[0].reference == "text-0123456789abcdef0123456789abcdef"
    assert releases[0].note
    # 余额回到 100/0
    assert reopened.summary("student", "student-1") == [{"metric": "credits", "limit": 100, "used": 0, "reserved": 0}]
    # 不变式没被 amount=0 的流水打歪
    committed, net, gap = reopened.ledger_invariant("student", "student-1", "credits")
    assert committed == net == gap == 0


def test_failed_job_reservation_is_released(tmp_path) -> None:
    usage_path = tmp_path / "usage.db"
    usage = ledger_at(usage_path)
    media = media_at(tmp_path / "media.db")
    job = media.create("image", "student-1", organization_id="org-1")
    media.fail_after_queue(job.job_id, "provider exploded")
    usage.reserve("student", "student-1", "credits", 8, reservation_id=f"{job.job_id}-credits")

    counts = sweep_orphan_reservations(usage, job_state_for=lambda reservation_id: job_verdict(media, reservation_id))

    assert counts["released"] == 1
    assert counts["released_amount"] == 8
    assert counts["finalized"] == 0
    assert reservation_rows(usage_path) == []
    assert reread(usage_path).summary("student", "student-1")[0]["reserved"] == 0


def test_succeeded_job_reservation_is_charged_not_released(tmp_path) -> None:
    """崩溃可能停在「任务已 SUCCEEDED」与「积分已扣」之间：此时必须补扣。"""
    usage_path = tmp_path / "usage.db"
    usage = ledger_at(usage_path)
    media = media_at(tmp_path / "media.db")
    job = media.create("image", "student-1", organization_id="org-1")
    media.start(job.job_id)
    media.succeed(job.job_id, asset_id="asset-1")
    usage.reserve("student", "student-1", "credits", 8, reservation_id=f"{job.job_id}-credits")

    counts = sweep_orphan_reservations(usage, job_state_for=lambda reservation_id: job_verdict(media, reservation_id))

    assert counts["finalized"] == 1
    assert counts["finalized_amount"] == 8
    assert counts["released"] == 0
    reopened = reread(usage_path)
    # 真的扣了钱
    assert reopened.committed("student", "student-1", "credits") == 8
    assert reopened.summary("student", "student-1") == [{"metric": "credits", "limit": 100, "used": 8, "reserved": 0}]
    # 预留已删，并且只有 charge、没有 release 分录
    assert reservation_rows(usage_path) == []
    charges = entries_of(reopened, "charge")
    assert [(entry.amount, entry.kind) for entry in charges] == [(-8, "charge")]
    assert entries_of(reopened, "release") == []
    committed, net, gap = reopened.ledger_invariant("student", "student-1", "credits")
    assert committed == net == 8 and gap == 0


def test_live_job_reservations_are_left_completely_alone(tmp_path) -> None:
    """排队再久也不碰：QUEUED 与 RUNNING 都必须原样保留。"""
    usage_path = tmp_path / "usage.db"
    usage = ledger_at(usage_path)
    media = media_at(tmp_path / "media.db")
    queued = media.create("image", "student-1", organization_id="org-1")
    running = media.create("video", "student-1", organization_id="org-1")
    media.start(running.job_id)
    usage.reserve("student", "student-1", "credits", 8, reservation_id=f"{queued.job_id}-credits")
    usage.reserve("student", "student-1", "credits", 60, reservation_id=f"{running.job_id}-credits")

    counts = sweep_orphan_reservations(usage, job_state_for=lambda reservation_id: job_verdict(media, reservation_id))

    assert counts["kept"] == 2
    assert counts["released"] == 0
    assert counts["finalized"] == 0
    # 两笔预留都还在，余额仍然被占着
    assert sorted(row[0] for row in reservation_rows(usage_path)) == sorted([f"{queued.job_id}-credits", f"{running.job_id}-credits"])
    assert reread(usage_path).summary("student", "student-1") == [{"metric": "credits", "limit": 100, "used": 0, "reserved": 68}]
    # 没有任何新流水
    assert reread(usage_path).list_entries(scope="student", scope_id="student-1", metric="credits", limit=500) == []


def test_reservation_whose_job_row_is_gone_is_released(tmp_path) -> None:
    usage_path = tmp_path / "usage.db"
    usage = ledger_at(usage_path)
    media = media_at(tmp_path / "media.db")
    usage.reserve("student", "student-1", "credits", 30, reservation_id="job-deadbeefdead-credits")

    counts = sweep_orphan_reservations(usage, job_state_for=lambda reservation_id: job_verdict(media, reservation_id))

    assert counts["released"] == 1
    assert counts["released_amount"] == 30
    assert reservation_rows(usage_path) == []
    assert reread(usage_path).summary("student", "student-1")[0]["reserved"] == 0


def test_sweeping_twice_is_idempotent(tmp_path) -> None:
    usage_path = tmp_path / "usage.db"
    usage = ledger_at(usage_path)
    media = media_at(tmp_path / "media.db")
    usage.reserve("student", "student-1", "credits", 11, reservation_id="text-0123456789abcdef0123456789abcdef")
    usage.reserve("student", "student-1", "credits", 30, reservation_id="job-deadbeefdead-credits")

    first = sweep_orphan_reservations(usage, job_state_for=lambda reservation_id: job_verdict(media, reservation_id))
    release_count_after_first = len(entries_of(reread(usage_path)))
    second = sweep_orphan_reservations(usage, job_state_for=lambda reservation_id: job_verdict(media, reservation_id))

    assert first["released"] == 2
    assert second == {"released": 0, "released_amount": 0, "finalized": 0, "finalized_amount": 0, "kept": 0, "skipped": 0}
    # 第二次没有再写任何分录
    assert len(entries_of(reread(usage_path))) == release_count_after_first == 2
    assert reread(usage_path).summary("student", "student-1")[0]["reserved"] == 0


def test_old_database_without_created_at_gets_the_column_added(tmp_path) -> None:
    """老库的 usage_reservations 只有 5 列；打开时必须自动补列且不报错。"""
    usage_path = tmp_path / "usage.db"
    with sqlite3.connect(usage_path) as connection:
        connection.execute("create table usage_reservations (reservation_id text primary key, scope text not null, scope_id text not null, metric text not null, amount integer not null)")
        connection.execute("insert into usage_reservations values ('text-legacy', 'student', 'student-1', 'credits', 7)")

    ledger = UsageLedger({}, usage_path)
    ledger.set_limit("student", "student-1", "credits", 100)

    with sqlite3.connect(usage_path) as connection:
        columns = [row[1] for row in connection.execute("pragma table_info(usage_reservations)").fetchall()]
    assert "created_at" in columns
    # 老行照常读回，时间戳是空串而不是崩溃
    assert reservation_rows(usage_path) == [("text-legacy", "student", "student-1", "credits", 7, "")]
    assert ledger.summary("student", "student-1")[0]["reserved"] == 7
    # 新写入的行带时间戳
    ledger.reserve("student", "student-1", "credits", 3, reservation_id="text-new")
    assert dict((row[0], row[5]) for row in reservation_rows(usage_path))["text-new"]
