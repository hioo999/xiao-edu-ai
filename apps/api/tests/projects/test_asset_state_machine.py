"""S1 三态状态机守卫测试：U1 迁移矩阵 / U6 列对齐 / U9 谓词组合。

全部使用合成 SQLite 库（tmp_path），不触碰真实库。
"""

from __future__ import annotations

import pytest

from apps.api.app.projects.catalog import CreativeAsset, CreativeAssetCatalog
from apps.api.app.projects.state_machine import (
    AssetStateMachine,
    IllegalTransition,
    is_in_review_queue,
    is_published,
)


@pytest.fixture
def catalog(tmp_path):
    return CreativeAssetCatalog(tmp_path / "assets.db")


@pytest.fixture
def machine(catalog):
    return AssetStateMachine(catalog)


@pytest.fixture
def draft(catalog):
    return catalog.create(
        project_id="proj-1",
        organization_id="org-1",
        owner_user_id="student-1",
        kind="webpage",
        title="我的作品",
        preview_url="",
        prompt="画一只猫",
    )


# --- U6：列对齐守卫 ---
def test_dataclass_has_thirty_fields():
    # 25 原始字段 + 5 个三态字段（work_state/submitted_at/submitted_by/reviewed_version_id/review_note）
    # + 8 个富化字段（summary/summary_source/cover_source/cover_prompt/cover_locked/
    #   summary_locked/title_source/cover_error）
    # + 2 个分类字段（subject/purpose，2026-11-15）= 40
    assert len(CreativeAsset.__dataclass_fields__) == 40


def test_persist_roundtrip_keeps_new_columns(catalog, draft):
    reloaded = catalog.get(draft.asset_id, "org-1")
    assert reloaded.work_state == "draft"
    assert reloaded.submitted_at == ""
    assert reloaded.submitted_by == ""
    assert reloaded.reviewed_version_id == ""
    assert reloaded.review_note == ""


def test_submit_populates_submitted_marker(catalog, draft, machine):
    submitted = machine.submit(draft, actor_id="student-1")
    reloaded = catalog.get(submitted.asset_id, "org-1")
    assert reloaded.work_state == "submitted"
    assert reloaded.submitted_at != ""
    assert reloaded.submitted_by == "student-1"


# --- U1：迁移矩阵 ---
def test_m2_submit_then_m4_approve(catalog, draft, machine):
    submitted = machine.submit(draft)
    assert submitted.work_state == "submitted"
    approved = machine.approve(submitted, reviewed_version_id="v-1")
    assert approved.review_state == "approved"
    assert approved.reviewed_version_id == "v-1"


def test_n1_draft_cannot_be_approved_directly(catalog, draft, machine):
    with pytest.raises(IllegalTransition):
        machine.approve(draft)  # 草稿未提交


def test_n2_approved_cannot_be_withdrawn(catalog, draft, machine):
    submitted = machine.submit(draft)
    approved = machine.approve(submitted)
    with pytest.raises(IllegalTransition):
        machine.withdraw(approved)  # 已出结果不允许打回 pending


def test_m5_reject_then_m6_resubmit(catalog, draft, machine):
    submitted = machine.submit(draft)
    rejected = machine.reject(submitted, review_note="标题不完整")
    assert rejected.review_state == "rejected"
    assert rejected.review_note == "标题不完整"
    # 被驳回后不能直接 approve（N3）
    with pytest.raises(IllegalTransition):
        machine.approve(rejected)
    # 学生按意见修改：rejected → draft
    back_to_draft = machine.resubmit(rejected)
    assert back_to_draft.work_state == "draft"
    assert back_to_draft.review_state == "pending"


def test_m8_takedown_published_work_then_restore_it(catalog, draft, machine):
    """已发布作品要能下架再恢复（管理端 PRD「已发布作品可以下架并恢复」）。

    设计文档 M1–M7 没有这条迁移，而展厅页对 approved 一直显示「下架」，
    走 M5 会被「必须 pending」挡成 409 —— 线上每一件真实作品都下不了架。
    """
    submitted = machine.submit(draft)
    approved = machine.approve(submitted, featured=True)
    taken = machine.takedown(approved, review_note="封面与内容不符")
    assert taken.review_state == "rejected"
    assert taken.review_note == "封面与内容不符"
    # 下架后不再算发布：展示墙按 is_published 取件
    assert not is_published(taken)
    # 精选标记保留：编辑部当初的决定不该被一次下架抹掉
    assert taken.featured is True

    # 恢复：M6 → M2 → M4，理由在重新送审时清空
    returned = machine.resubmit(taken)
    assert returned.review_note == ""
    resubmitted = machine.submit(returned)
    restored = machine.approve(resubmitted)
    assert restored.review_state == "approved"
    assert is_published(restored)


def test_m8_rejects_draft_and_pending_work(catalog, draft, machine):
    # 草稿没上过墙，没有「下架」可言（N1）
    with pytest.raises(IllegalTransition):
        machine.takedown(draft)
    # 还在待审的走 M5，不走 M8，避免两条路径语义重叠
    with pytest.raises(IllegalTransition):
        machine.takedown(machine.submit(draft))


def test_m7_approved_iterate_back_to_draft(catalog, draft, machine):
    submitted = machine.submit(draft)
    approved = machine.approve(submitted)
    iterated = machine.iterate(approved)
    assert iterated.work_state == "draft"
    assert iterated.review_state == "pending"
    # 已发布内容（review_state）在迭代期间不被静默改写：M7 只动创作态回退
    assert iterated.reviewed_version_id == ""  # 本批迭代未重建版本实体，留 S4


def test_n6_deleted_asset_rejects_all_transitions(catalog, draft, machine):
    catalog.soft_delete(draft.asset_id, "org-1", actor_id="admin")
    with pytest.raises(IllegalTransition):
        machine.submit(catalog.get(draft.asset_id, "org-1", include_deleted=True))
    with pytest.raises(IllegalTransition):
        machine.withdraw(catalog.get(draft.asset_id, "org-1", include_deleted=True))


# --- U9：谓词组合矩阵 ---
def _asset(work_state, review_state, visibility="organization", deleted_at=""):
    return CreativeAsset(
        asset_id="a-1", project_id="p-1", organization_id="o-1", owner_user_id="s-1",
        kind="webpage", title="t", preview_url="", prompt="x", review_state=review_state,
        visibility=visibility, deleted_at=deleted_at, work_state=work_state,
    )


def test_predicate_draft_pending():
    a = _asset("draft", "pending")
    assert not is_published(a)
    assert not is_in_review_queue(a)


def test_predicate_submitted_pending_in_queue():
    a = _asset("submitted", "pending")
    assert not is_published(a)
    assert is_in_review_queue(a)


def test_predicate_submitted_approved_organization_published():
    a = _asset("submitted", "approved", visibility="organization")
    assert is_published(a)
    assert not is_in_review_queue(a)


def test_predicate_submitted_approved_private_not_published():
    a = _asset("submitted", "approved", visibility="private")
    assert not is_published(a)


def test_predicate_submitted_rejected_not_in_queue():
    a = _asset("submitted", "rejected")
    assert not is_published(a)
    assert not is_in_review_queue(a)


def test_predicate_deleted_never_published_or_queued():
    a = _asset("submitted", "approved", deleted_at="2026-11-06T00:00:00+00:00")
    assert not is_published(a)
    assert not is_in_review_queue(a)


def test_predicate_illegal_combo_draft_approved_not_published():
    a = _asset("draft", "approved")  # 非法组合，仍不应判定为已发布
    assert not is_published(a)
    assert not is_in_review_queue(a)
