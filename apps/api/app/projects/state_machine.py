"""作品三态状态机（S1 地基，2026-11-06 拍板）。

把「创作态」(``work_state``: ``draft`` / ``submitted``) 与「审核态」(``review_state``:
``pending`` / ``approved`` / ``rejected``) 拆成两个正交维度，所有写入路径经此服务，
避免 ``catalog.review()`` 被任意调用绕过迁移合法性（设计文档 3.4 / 3.5）。

本批只落地状态机内核 + 两个复合谓词 + 数据列；路由层写入口统一（W07/W08/W09 改走本服务、
``catalog.review()`` 收窄为只能经本服务调用）与版本审核（S4）在后续批完成。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from .catalog import CreativeAsset

WORK_STATES = ("draft", "submitted")
REVIEW_STATES = ("pending", "approved", "rejected")


def _now() -> str:
    """ISO-8601 UTC timestamp used for the submit marker."""
    return datetime.now(timezone.utc).isoformat()


class IllegalTransition(ValueError):
    """Raised when a state-machine migration is not allowed (设计 3.3 的 N1–N6)."""


def is_published(asset: CreativeAsset) -> bool:
    """复合发布判定（设计 3.6 谓词一）。

    未软删 + 创作态已提交 + 审核通过 + 机构可见。版本有效性（``reviewed_version_id``）
    的兜底留在 S4 版本审核批处理；本批不强制，以保证存量作品回填后展示墙不空（D3）。
    """
    if asset.deleted_at:
        return False
    return (
        asset.work_state == "submitted"
        and asset.review_state == "approved"
        and asset.visibility == "organization"
    )


def is_in_review_queue(asset: CreativeAsset) -> bool:
    """审核队列唯一入口判定（设计 3.6 谓词二）。

    未软删 + 创作态已提交 + 审核态待审。草稿、已决、已软删一律不进队列。
    """
    if asset.deleted_at:
        return False
    return asset.work_state == "submitted" and asset.review_state == "pending"


class AssetStateMachine:
    """创作态/审核态正交状态机，所有写入路径必经此服务（设计 3.4）。

    持有 ``CreativeAssetCatalog``，迁移成功后落库（与 ``catalog.review`` 同风格）。
    ``catalog`` 可为 SQLite / PG 两种实现，两者都暴露 ``_assets`` 与 ``_persist``。
    """

    def __init__(self, catalog) -> None:
        self._catalog = catalog

    # --- M1 创建：work_state 默认 draft，由 catalog.create 负责，这里不另起 ---

    def submit(self, asset: CreativeAsset, *, actor_id: str = "", at: str | None = None) -> CreativeAsset:
        """M2：draft → submitted。学生提交审核 / 教师代交。"""
        if asset.deleted_at:
            raise IllegalTransition("deleted asset cannot be submitted (N6)")
        if asset.work_state != "draft":
            raise IllegalTransition("only a draft can be submitted")
        submitted = replace(
            asset,
            work_state="submitted",
            submitted_at=at or _now(),
            submitted_by=(actor_id or asset.owner_user_id),
        )
        self._persist(submitted)
        return submitted

    def withdraw(self, asset: CreativeAsset) -> CreativeAsset:
        """M3：submitted/pending → draft。仅当审核态仍为 pending 才允许撤回。"""
        if asset.deleted_at:
            raise IllegalTransition("deleted asset cannot be withdrawn (N6)")
        if asset.work_state != "submitted":
            raise IllegalTransition("only a submitted work can be withdrawn")
        if asset.review_state != "pending":
            # 已开始审核 / 已出结果不允许无声打回（N2）
            raise IllegalTransition("cannot withdraw a work already under review or decided (N2)")
        withdrawn = replace(asset, work_state="draft", submitted_at="", submitted_by="")
        self._persist(withdrawn)
        return withdrawn

    def approve(self, asset: CreativeAsset, *, reviewed_version_id: str = "", review_note: str = "", featured: bool | None = None, actor_id: str = "") -> CreativeAsset:
        """M4：submitted/pending → submitted/approved。必须已提交且仍待审。

        ``featured`` 是展示精选标记，与审核态正交；传 ``None`` 表示不改（默认不碰）。
        """
        if asset.deleted_at:
            raise IllegalTransition("deleted asset cannot be reviewed (N6)")
        if asset.work_state != "submitted" or asset.review_state != "pending":
            # N1：草稿未提交不能审；N3：被驳回须经 resubmit→submit 重新入队，禁止直接通过
            raise IllegalTransition("only a submitted & pending work can be approved (N1/N3)")
        approved = replace(
            asset,
            review_state="approved",
            reviewed_version_id=reviewed_version_id or asset.reviewed_version_id,
            review_note=review_note,
        )
        if featured is not None:
            approved = replace(approved, featured=featured)
        self._persist(approved)
        return approved

    def reject(self, asset: CreativeAsset, *, review_note: str = "", featured: bool | None = None, actor_id: str = "") -> CreativeAsset:
        """M5：submitted/pending → submitted/rejected。建议必填 review_note。"""
        if asset.deleted_at:
            raise IllegalTransition("deleted asset cannot be reviewed (N6)")
        if asset.work_state != "submitted" or asset.review_state != "pending":
            raise IllegalTransition("only a submitted & pending work can be rejected (N1)")
        rejected = replace(asset, review_state="rejected", review_note=review_note)
        if featured is not None:
            rejected = replace(rejected, featured=featured)
        self._persist(rejected)
        return rejected

    def takedown(self, asset: CreativeAsset, *, review_note: str = "", actor_id: str = "") -> CreativeAsset:
        """M8：submitted/approved → submitted/rejected。管理员下架已发布作品。

        设计文档 M1–M7 漏了这一条，而管理端 PRD 明确要求「已发布作品可以下架并恢复」
        （``admin-prd-v1.md:144``）、展厅页对 approved 也一直显示「下架」按钮。没有 M8 时
        那个按钮每一次都撞 :meth:`reject` 的 N1 前置检查、直接 409 —— 线上 54 件全 approved，
        等于「下架」对任何一件真实作品都不可用。

        与 M5 的区别仅在起点：M5 撤的是还没给人看的待审件，M8 撤的是已经挂在作品墙上的，
        所以理由同样必填（学生/老师要知道自己作品为什么消失）。``featured`` 刻意保留：
        展示墙按 :func:`is_published` 判定，已下架的自然不出现；恢复时编辑部当初的精选决定还在。
        """
        if asset.deleted_at:
            raise IllegalTransition("deleted asset cannot be taken down (N6)")
        if asset.work_state != "submitted":
            # 草稿根本没上过墙，没有「下架」可言（N1）。
            raise IllegalTransition("only a submitted work can be taken down")
        if asset.review_state != "approved":
            raise IllegalTransition("only an approved work can be taken down; use reject for pending works")
        taken = replace(asset, review_state="rejected", review_note=review_note)
        self._persist(taken)
        return taken

    def resubmit(self, asset: CreativeAsset) -> CreativeAsset:
        """M6：submitted/rejected → draft。学生按意见修改，需重新提交才再次入队。

        已发布作品回到草稿走 :meth:`iterate`（M7），不在本方法。
        """
        if asset.deleted_at:
            raise IllegalTransition("deleted asset cannot be edited (N6)")
        if asset.work_state != "submitted":
            raise IllegalTransition("only a submitted work can be returned to draft for editing")
        if asset.review_state == "approved":
            raise IllegalTransition("use iterate() to build a new draft from an approved work (M7)")
        returned = replace(
            asset,
            work_state="draft",
            submitted_at="",
            submitted_by="",
            review_state="pending",
            reviewed_version_id="",
            review_note="",
        )
        self._persist(returned)
        return returned

    def iterate(self, asset: CreativeAsset) -> CreativeAsset:
        """M7：submitted/approved → draft。基于已发布版本继续迭代。

        本批只回退创作态（已发布内容保持不变）；「只新建草稿版本、不改已发布版本」
        的版本实体处理留 S4 版本审核批。
        """
        if asset.deleted_at:
            raise IllegalTransition("deleted asset cannot be iterated (N6)")
        if asset.work_state != "submitted":
            raise IllegalTransition("only a submitted work can be iterated")
        iterated = replace(
            asset,
            work_state="draft",
            submitted_at="",
            submitted_by="",
            review_state="pending",
            reviewed_version_id="",
            review_note="",
        )
        self._persist(iterated)
        return iterated

    # --- 内部落库（与 catalog 自身方法同风格） ---
    def _persist(self, asset: CreativeAsset) -> None:
        self._catalog._assets[asset.asset_id] = asset
        self._catalog._persist(asset)
