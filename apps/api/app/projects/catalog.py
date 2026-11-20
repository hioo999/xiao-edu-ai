from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import uuid

from .assets import AssetKind


def _now() -> str:
    """ISO-8601 UTC timestamp used for the trash markers."""
    return datetime.now(timezone.utc).isoformat()


# The only provenance values a work may carry.
#   student        —— 学生自己在平台上创作的
#   teacher_upload —— 教师从校外汇入的作品（可能归属某个学生或作为平台作品）
#   platform       —— 平台预置的示例内容
WORK_ORIGINS = frozenset({"student", "teacher_upload", "platform"})
DEFAULT_ORIGIN = "student"


def normalize_origin(origin: str | None) -> str:
    """Coerces an unknown origin onto ``DEFAULT_ORIGIN``.

    Guarding here keeps a bad ``origin`` from ever reaching storage, where a
    typo would silently make a work invisible to every ``origin`` filter.
    """
    value = (origin or "").strip().lower()
    return value if value in WORK_ORIGINS else DEFAULT_ORIGIN


def normalize_origin_filter(origin: str | None) -> str | None:
    """Turns an ``origin`` query value into a filter (``None`` means「全部」).

    ``GET /works/showcase?origin=`` must behave exactly like omitting the
    parameter, so an empty string, ``all`` and an unknown value all mean
    「不过滤」 and never silently hide works.
    """
    value = (origin or "").strip().lower()
    if not value or value == "all":
        return None
    return value if value in WORK_ORIGINS else None


# 作品分类词表（2026-11-15 拍板）：学科 + 用途两个受控枚举。
# 受控值避免老师自由输入产生「语文/语文教学/语文课」这类同义分叉，
# 展示墙筛选才能稳定命中。新增取值只需改这里 + 前端的选项常量。
WORK_SUBJECTS = frozenset({"语文", "数学", "英语", "科学", "综合"})
WORK_PURPOSES = frozenset({"游戏互动", "知识学习", "绘本漫画", "科普探究", "故事剧场", "自由创作"})


def normalize_classification_filter(value: str | None, allowed: frozenset[str]) -> str | None:
    """单值筛选归一（学科用）：空串、all、未知值都当「不过滤」。

    与 ``normalize_origin_filter`` 同口径：一个写错的值不能把作品悄悄筛没。
    """
    text = (value or "").strip()
    if not text or text == "all":
        return None
    return text if text in allowed else None


def normalize_purpose(value: str | None) -> str:
    """用途多值归一：逗号/顿号分隔，去空白、去重、丢弃非法值，保序。

    作品字段以逗号连接多个用途（如 ``游戏互动,知识学习``）。老师手填可能
    带顿号或空格，这里统一成 ``值1,值2`` 的规范串；全非法时返回空串。
    """
    text = (value or "").strip()
    if not text or text == "all":
        return ""
    parts = [p.strip() for p in text.replace("、", ",").split(",")]
    kept: list[str] = []
    for part in parts:
        if part and part in WORK_PURPOSES and part not in kept:
            kept.append(part)
    return ",".join(kept)


def purpose_values(value: str | None) -> frozenset[str]:
    """把用途字段拆成集合，用于「包含任一」匹配。"""
    return frozenset(p.strip() for p in (value or "").split(",") if p.strip())


def normalize_purpose_filter(value: str | None) -> frozenset[str]:
    """用途筛选归一：支持逗号分隔多值（命中任一即可）。

    空串、all、全部非法值都当「不过滤」，避免写错的筛选把作品悄悄筛没。
    """
    text = (value or "").strip()
    if not text or text == "all":
        return frozenset()
    wanted = purpose_values(normalize_purpose(text))
    return wanted or frozenset()


@dataclass(frozen=True)
class CreativeAsset:
    asset_id: str
    project_id: str
    organization_id: str
    owner_user_id: str
    kind: AssetKind
    title: str
    preview_url: str
    prompt: str
    review_state: str = "pending"
    featured: bool = False
    cover_url: str = ""
    process_steps: tuple[str, ...] = ()
    grade_min: int = 3
    grade_max: int = 6
    visibility: str = "organization"
    is_example: bool = False
    lyrics: str = ""
    duration_seconds: int | None = None
    content: str = ""
    # 作品创建时对应的项目版本，用于下载时精确取回被审核的那一版内容。
    # 默认空串兼容存量数据（只能退回标题匹配）。
    version_id: str = ""
    # 软删除标记：三个字段全为空表示作品正常，deleted_at 非空表示作品已移入回收站。
    # 带默认值的尾部字段，不会破坏既有按位置构造的调用点。
    deleted_at: str = ""
    deleted_by: str = ""
    deleted_reason: str = ""
    # 作品来源出处，和 ``is_example`` 是两个不同维度：
    # ``origin`` 回答「这件作品是谁做的、从哪来」，``is_example`` 回答
    # 「是否作为示例展示」。教师上传的校外作品必须能和学生自建作品区分开，
    # 否则展示墙会把老师传上来的作品标成「同学作品」。
    # 取值：student | teacher_upload | platform。
    origin: str = "student"
    # 来源补充信息：教师上传时存原始文件名，便于按批次追溯。
    origin_ref: str = ""
    # 三态分离（2026-11-06 拍板，见 docs/plans/2026-11-06-asset-tri-state-and-version-review-design.md）。
    # ``work_state`` 创作态与 ``review_state`` 审核态正交：学生在「草稿 / 已提交」间驱动，
    # 教师在「待审 / 通过 / 驳回」间驱动。默认 ``draft`` 兼容存量数据与既有按位置构造的调用点。
    work_state: str = "draft"
    # 提交时刻（ISO-8601 UTC），用于审核队列排序与审计。
    submitted_at: str = ""
    # 提交人 user_id（教师代交场景）。
    submitted_by: str = ""
    # 审核通过的那一版 ``HtmlVersion.version_id``，与 ``version_id``（创建时版本）分离。
    reviewed_version_id: str = ""
    # 审核意见（教师驳回/通过时可选填写）。
    review_note: str = ""
    # ---- 富化（enrichment）子系统字段，全部带默认值，追加在尾部，不破坏既有
    # 按位置构造的调用点。这 8 个字段都参与跨进程指纹，否则 worker 写完后
    # API 进程不会重载，展厅就永远看不到自动生成的封面与简介。
    # 作品简介（家长/访客看到的介绍语）。
    summary: str = ""
    # 简介来源：'' | ai | manual | template。
    summary_source: str = ""
    # 封面来源：none | ai | origin | doc_embed | video_frame | manual。
    cover_source: str = "none"
    # 生成封面时实际使用的提示词，便于复现与排查。
    cover_prompt: str = ""
    # 手工锁定：自动流程不得覆盖老师已经认可的结果。
    cover_locked: bool = False
    summary_locked: bool = False
    # 标题来源：manual | filename_clean | fallback | legacy。
    # 列默认 'legacy'（给 ALTER 后的存量行），``create()`` 形参默认 'manual'。
    title_source: str = "legacy"
    # 最近一次封面生成失败的原因（≤200 字），成功时清空。
    cover_error: str = ""
    # 作品分类（2026-11-15）：学科 + 用途，受控枚举，默认空串兼容存量。
    # 与富化字段一致追加在尾部，不破坏既有按位置构造的调用点。
    subject: str = ""
    purpose: str = ""

    @property
    def is_deleted(self) -> bool:
        """True while the work sits in the trash."""
        return bool(self.deleted_at)


# ---------------------------------------------------------------------------
# 三态分离复合判定（2026-11-06 拍板，见 docs/plans/2026-11-06-asset-tri-state-and-version-review-design.md 3.6）。
# 把散落的 ``review_state == "approved"`` 判定收敛为两个可复用谓词，避免 12 处各写一遍且口径漂移。
#
# 说明：``is_published`` 不强制 ``reviewed_version_id`` 非空——真实库 50 件存量经 D3 回填后
# ``reviewed_version_id`` 全部留空（html_versions 0 行），强制非空会让展示墙整体变空，违背 D3
# 「保持可见性不变」。版本有效性由下游 R23（reviewed_version）的 5.5 兜底（文件即版本 / title 兜底）
# 把关，不在此处硬拦。
# ---------------------------------------------------------------------------

def is_published(asset: "CreativeAsset") -> bool:
    """对外可公开访问 / 可展示 / 可分享 / 可下载（非作者会话）的复合判定。

    等价于：未软删 且 已提交 且 审核通过 且 机构可见。
    """
    return (
        not asset.deleted_at
        and asset.work_state == "submitted"
        and asset.review_state == "approved"
        and asset.visibility == "organization"
    )


def is_in_review_queue(asset: "CreativeAsset") -> bool:
    """是否处于教师审核队列（已提交且待审）。"""
    return (
        not asset.deleted_at
        and asset.work_state == "submitted"
        and asset.review_state == "pending"
    )


class CreativeAssetCatalog:
    def __init__(self, storage_path: str | Path | None = None) -> None:
        self._assets: dict[str, CreativeAsset] = {}
        self._storage_path = Path(storage_path) if storage_path else None
        self._storage_fingerprint: tuple[tuple[object, ...], ...] | None = None
        if self._storage_path:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize_storage()
            self._load_storage()
            self._storage_fingerprint = self._read_fingerprint()

    def _connect(self) -> sqlite3.Connection:
        if not self._storage_path:
            raise RuntimeError("asset persistence is not configured")
        connection = sqlite3.connect(self._storage_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize_storage(self) -> None:
        with self._connect() as connection:
            connection.execute("""create table if not exists creative_assets (
                asset_id text primary key, project_id text not null, organization_id text not null,
                owner_user_id text not null, kind text not null, title text not null, preview_url text not null,
                prompt text not null, review_state text not null, featured integer not null,
                cover_url text not null default '', process_steps text not null default '[]',
                grade_min integer not null default 3, grade_max integer not null default 6,
                visibility text not null default 'organization', is_example integer not null default 0,
                lyrics text not null default '', duration_seconds integer, content text not null default '',
                version_id text not null default '',
                deleted_at text not null default '', deleted_by text not null default '',
                deleted_reason text not null default '',
                origin text not null default 'student', origin_ref text not null default '',
                work_state text not null default 'draft', submitted_at text not null default '',
                submitted_by text not null default '', reviewed_version_id text not null default '',
                review_note text not null default '',
                summary text not null default '', summary_source text not null default '',
                cover_source text not null default 'none', cover_prompt text not null default '',
                cover_locked integer not null default 0, summary_locked integer not null default 0,
                title_source text not null default 'legacy', cover_error text not null default '',
                subject text not null default '', purpose text not null default ''
            )""")
            columns = {row[1] for row in connection.execute("pragma table_info(creative_assets)")}
            migrations = {
                "cover_url": "alter table creative_assets add column cover_url text not null default ''",
                "process_steps": "alter table creative_assets add column process_steps text not null default '[]'",
                "grade_min": "alter table creative_assets add column grade_min integer not null default 3",
                "grade_max": "alter table creative_assets add column grade_max integer not null default 6",
                "visibility": "alter table creative_assets add column visibility text not null default 'organization'",
                "is_example": "alter table creative_assets add column is_example integer not null default 0",
                "lyrics": "alter table creative_assets add column lyrics text not null default ''",
                "duration_seconds": "alter table creative_assets add column duration_seconds integer",
                "content": "alter table creative_assets add column content text not null default ''",
                "version_id": "alter table creative_assets add column version_id text not null default ''",
                "deleted_at": "alter table creative_assets add column deleted_at text not null default ''",
                "deleted_by": "alter table creative_assets add column deleted_by text not null default ''",
                "deleted_reason": "alter table creative_assets add column deleted_reason text not null default ''",
                "origin": "alter table creative_assets add column origin text not null default 'student'",
                "origin_ref": "alter table creative_assets add column origin_ref text not null default ''",
                "work_state": "alter table creative_assets add column work_state text not null default 'draft'",
                "submitted_at": "alter table creative_assets add column submitted_at text not null default ''",
                "submitted_by": "alter table creative_assets add column submitted_by text not null default ''",
                "reviewed_version_id": "alter table creative_assets add column reviewed_version_id text not null default ''",
                "review_note": "alter table creative_assets add column review_note text not null default ''",
                "summary": "alter table creative_assets add column summary text not null default ''",
                "summary_source": "alter table creative_assets add column summary_source text not null default ''",
                "cover_source": "alter table creative_assets add column cover_source text not null default 'none'",
                "cover_prompt": "alter table creative_assets add column cover_prompt text not null default ''",
                "cover_locked": "alter table creative_assets add column cover_locked integer not null default 0",
                "summary_locked": "alter table creative_assets add column summary_locked integer not null default 0",
                "title_source": "alter table creative_assets add column title_source text not null default 'legacy'",
                "cover_error": "alter table creative_assets add column cover_error text not null default ''",
                "subject": "alter table creative_assets add column subject text not null default ''",
                "purpose": "alter table creative_assets add column purpose text not null default ''",
            }
            for column, statement in migrations.items():
                if column not in columns:
                    connection.execute(statement)
            self._backfill_upload_origin(connection)

    @staticmethod
    def _backfill_upload_origin(connection) -> None:
        """One-off heuristic backfill of ``origin`` for rows written before it existed.

        Old rows cannot tell us their real provenance, but there is one reliable
        signal: ``upload_external_work`` (the teacher upload endpoint) is the only
        code path that ever wrote a ``project_id`` starting with ``upload-``.
        So teacher uploads are exactly the rows whose ``project_id`` has that
        prefix — everything else stays ``student``.

        This is a heuristic, not an exact source record: a hand-crafted
        ``project_id`` with that prefix would also be reclassified. It is safe to
        run on every start because the ``origin = 'student'`` predicate makes it
        idempotent — a row is only rewritten once.
        """
        connection.execute(
            "update creative_assets set origin = 'teacher_upload' "
            "where origin = 'student' and project_id like 'upload-%'"
        )

    def _load_storage(self) -> None:
        with self._connect() as connection:
            rows = connection.execute("select * from creative_assets").fetchall()
        # Build a fresh dict and swap it in atomically: concurrent readers either see
        # the old snapshot or the new one, never a half-updated catalog.
        snapshot: dict[str, CreativeAsset] = {}
        for row in rows:
            try:
                process_steps = tuple(str(step) for step in json.loads(row["process_steps"]) if str(step).strip())
            except (TypeError, json.JSONDecodeError):
                process_steps = ()
            snapshot[row["asset_id"]] = CreativeAsset(
                row["asset_id"], row["project_id"], row["organization_id"], row["owner_user_id"], row["kind"],
                row["title"], row["preview_url"], row["prompt"], row["review_state"], bool(row["featured"]),
                row["cover_url"], process_steps, row["grade_min"], row["grade_max"], row["visibility"], bool(row["is_example"]), row["lyrics"], row["duration_seconds"], row["content"],
                row["version_id"],
                row["deleted_at"], row["deleted_by"], row["deleted_reason"],
                row["origin"] or "student", row["origin_ref"] or "",
                row["work_state"] if "work_state" in row.keys() else "draft",
                row["submitted_at"] if "submitted_at" in row.keys() else "",
                row["submitted_by"] if "submitted_by" in row.keys() else "",
                row["reviewed_version_id"] if "reviewed_version_id" in row.keys() else "",
                row["review_note"] if "review_note" in row.keys() else "",
                row["summary"] if "summary" in row.keys() else "",
                row["summary_source"] if "summary_source" in row.keys() else "",
                row["cover_source"] if "cover_source" in row.keys() else "none",
                row["cover_prompt"] if "cover_prompt" in row.keys() else "",
                bool(row["cover_locked"]) if "cover_locked" in row.keys() else False,
                bool(row["summary_locked"]) if "summary_locked" in row.keys() else False,
                row["title_source"] if "title_source" in row.keys() else "legacy",
                row["cover_error"] if "cover_error" in row.keys() else "",
                row["subject"] if "subject" in row.keys() else "",
                row["purpose"] if "purpose" in row.keys() else "",
            )
        self._assets = snapshot

    def _read_fingerprint(self) -> tuple[tuple[object, ...], ...]:
        """跨进程变更探针：只查短列 + content 长度，不拉正文。

        生成 worker 在独立进程写 ``creative_assets``，API 进程持有内存目录，
        读接口必须能感知这些写入。全表 ``select *`` 会把真实库里 >100 MB 的
        ``content`` 每个请求都读一遍，所以只在指纹变化时才全量重载。
        """
        with self._connect() as connection:
            rows = connection.execute(
                "select asset_id, title, preview_url, prompt, review_state, work_state, "
                "visibility, featured, deleted_at, origin, length(content), "
                # 富化字段必须进指纹：独立 worker 进程改了 cover_url / summary 后，
                # API 进程如果指纹不变就不会重载，展厅永远看不到自动生成的封面。
                "cover_url, summary, cover_source, cover_error, title_source, "
                "cover_locked, summary_locked, subject, purpose "
                "from creative_assets order by asset_id"
            ).fetchall()
        return tuple(tuple(row) for row in rows)

    def _sync_from_storage(self) -> None:
        """读前同步其他进程（worker / 另一个 API 实例）写入的作品。

        PostgreSQL 版在每个读方法前都 ``_refresh()``，SQLite 版此前只在启动时
        加载一次，导致学生生成图片后「我的作品」为空、作品详情 404、展示墙与
        分享都拿不到新作品。这里用轻量指纹补齐同一语义。
        """
        if not self._storage_path:
            return
        current = self._read_fingerprint()
        if current == self._storage_fingerprint:
            return
        self._load_storage()
        self._storage_fingerprint = current

    def _persist(self, asset: CreativeAsset) -> None:
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("""insert into creative_assets (
                asset_id, project_id, organization_id, owner_user_id, kind, title, preview_url, prompt,
                review_state, featured, cover_url, process_steps, grade_min, grade_max, visibility, is_example, lyrics, duration_seconds, content, version_id,
                deleted_at, deleted_by, deleted_reason, origin, origin_ref,
                work_state, submitted_at, submitted_by, reviewed_version_id, review_note,
                summary, summary_source, cover_source, cover_prompt, cover_locked, summary_locked, title_source, cover_error,
                subject, purpose
            ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            on conflict(asset_id) do update set
                title=excluded.title, preview_url=excluded.preview_url, prompt=excluded.prompt,
                review_state=excluded.review_state, featured=excluded.featured, cover_url=excluded.cover_url,
                process_steps=excluded.process_steps, grade_min=excluded.grade_min, grade_max=excluded.grade_max,
                visibility=excluded.visibility, is_example=excluded.is_example, lyrics=excluded.lyrics, duration_seconds=excluded.duration_seconds, content=excluded.content, version_id=excluded.version_id,
                deleted_at=excluded.deleted_at, deleted_by=excluded.deleted_by, deleted_reason=excluded.deleted_reason,
                origin=excluded.origin, origin_ref=excluded.origin_ref,
                work_state=excluded.work_state, submitted_at=excluded.submitted_at, submitted_by=excluded.submitted_by, reviewed_version_id=excluded.reviewed_version_id, review_note=excluded.review_note,
                summary=excluded.summary, summary_source=excluded.summary_source, cover_source=excluded.cover_source,
                cover_prompt=excluded.cover_prompt, cover_locked=excluded.cover_locked, summary_locked=excluded.summary_locked,
                title_source=excluded.title_source, cover_error=excluded.cover_error,
                subject=excluded.subject, purpose=excluded.purpose""", (
                asset.asset_id, asset.project_id, asset.organization_id, asset.owner_user_id, asset.kind,
                asset.title, asset.preview_url, asset.prompt, asset.review_state, int(asset.featured),
                asset.cover_url, json.dumps(asset.process_steps, ensure_ascii=False), asset.grade_min,
                asset.grade_max, asset.visibility, int(asset.is_example), asset.lyrics, asset.duration_seconds, asset.content, asset.version_id,
                asset.deleted_at, asset.deleted_by, asset.deleted_reason,
                asset.origin, asset.origin_ref,
                asset.work_state, asset.submitted_at, asset.submitted_by, asset.reviewed_version_id, asset.review_note,
                asset.summary, asset.summary_source, asset.cover_source, asset.cover_prompt,
                int(asset.cover_locked), int(asset.summary_locked), asset.title_source, asset.cover_error,
                asset.subject, asset.purpose,
            ))

    def create(self, *, project_id: str, organization_id: str, owner_user_id: str, kind: AssetKind, title: str, preview_url: str, prompt: str, cover_url: str = "", process_steps: tuple[str, ...] = (), grade_min: int = 3, grade_max: int = 6, visibility: str = "organization", is_example: bool = False, lyrics: str = "", duration_seconds: int | None = None, content: str = "", version_id: str = "", origin: str = "student", origin_ref: str = "", summary: str = "", summary_source: str = "", cover_source: str = "none", cover_prompt: str = "", cover_locked: bool = False, summary_locked: bool = False, title_source: str = "manual", cover_error: str = "", subject: str = "", purpose: str = "") -> CreativeAsset:
        asset = CreativeAsset(f"asset-{uuid.uuid4().hex[:12]}", project_id, organization_id, owner_user_id, kind, title, preview_url, prompt, cover_url=cover_url, process_steps=process_steps, grade_min=grade_min, grade_max=grade_max, visibility=visibility, is_example=is_example, lyrics=lyrics, duration_seconds=duration_seconds, content=content, version_id=version_id, origin=normalize_origin(origin), origin_ref=(origin_ref or "").strip(), summary=summary, summary_source=summary_source, cover_source=cover_source, cover_prompt=cover_prompt, cover_locked=cover_locked, summary_locked=summary_locked, title_source=title_source, cover_error=cover_error, subject=(subject or "").strip(), purpose=normalize_purpose(purpose))
        self._assets[asset.asset_id] = asset
        self._persist(asset)
        return asset

    def upsert_student_webpage(self, *, project_id: str, organization_id: str, owner_user_id: str, title: str, prompt: str, version_id: str) -> CreativeAsset:
        """生成网页时复用单一作品，避免同一 project 反复生成产生多个 asset 副本。

        问题 B 根因修复（设计文档 1.1）：``POST /projects/{id}/html/generate`` 每次调用
        都会新建一条 ``CreativeAsset``，导致审核队列堆同一作品的多个副本。这里改为：
        同一 ``(project_id, owner_user_id, organization)`` 下若已存在 ``student`` 来源的作品，
        就地更新其标题 / 提示词 / 版本号（保留 ``asset_id`` 与既有审核态），否则新建。
        经 ``list_for_owner`` 取现存实体，SQLite 与 PostgreSQL 双份存储路径均可正确刷新与落库。
        """
        existing = next(
            (asset for asset in self.list_for_owner(owner_user_id, organization_id)
             if asset.project_id == project_id and asset.origin == "student"),
            None,
        )
        if existing is None:
            return self.create(
                project_id=project_id, organization_id=organization_id, owner_user_id=owner_user_id,
                kind="webpage", title=title, preview_url="", prompt=prompt, version_id=version_id,
                origin="student",
            )
        updated = replace(existing, title=title, prompt=prompt, version_id=version_id)
        self._assets[existing.asset_id] = updated
        self._persist(updated)
        return updated

    def get(self, asset_id: str, organization_id: str, *, include_deleted: bool = False) -> CreativeAsset:
        """Returns one work of the organization.

        A trashed work is reported exactly like a missing one (``KeyError``) so
        that every downstream reader — review, download, media, interactions and
        the three public share endpoints — loses access the moment the work is
        moved to the trash, without needing to know about the trash at all.
        """
        self._sync_from_storage()
        asset = self._assets.get(asset_id)
        if asset is None or asset.organization_id != organization_id:
            raise KeyError(asset_id)
        if asset.deleted_at and not include_deleted:
            raise KeyError(asset_id)
        return asset

    def find_any(self, asset_id: str) -> CreativeAsset | None:
        """按编号取一件作品，不要求机构，取到已删除的也返回。

        ``/public-works/`` 静态托管是匿名入口，请求里没有机构上下文，没法用
        :meth:`get`。可见性判定交给调用方（那里有 ``is_published`` 与会话），
        这里只负责「存在就给我」，免得为了一个公开路由去扫全表。
        """
        self._sync_from_storage()
        return self._assets.get(asset_id)

    def list_for_owner(self, owner_user_id: str, organization_id: str) -> list[CreativeAsset]:
        self._sync_from_storage()
        return [asset for asset in self._assets.values() if asset.owner_user_id == owner_user_id and asset.organization_id == organization_id and not asset.deleted_at]

    def list_for_review(self, organization_id: str, *, kind: str | None = None, review_state: str | None = None, featured: bool | None = None, search: str | None = None, origin: str | None = None, subject: str | None = None, purpose: str | None = None) -> list[CreativeAsset]:
        self._sync_from_storage()
        normalized_search = search.strip().lower() if search else None
        wanted_origin = normalize_origin_filter(origin)
        wanted_subject = normalize_classification_filter(subject, WORK_SUBJECTS)
        wanted_purposes = normalize_purpose_filter(purpose)
        assets = []
        for asset in self._assets.values():
            if asset.organization_id != organization_id or asset.deleted_at:
                continue
            # 三态分离（R45/R05）：审核队列只收「已提交」作品，草稿（work_state=draft）
            # 不得进入审核列表，否则教师会看到未交的作业、学生也能绕过审核。
            if asset.work_state != "submitted":
                continue
            if kind and asset.kind != kind:
                continue
            if review_state and asset.review_state != review_state:
                continue
            if featured is not None and asset.featured != featured:
                continue
            if wanted_origin and normalize_origin(asset.origin) != wanted_origin:
                continue
            if wanted_subject and asset.subject != wanted_subject:
                continue
            if wanted_purposes and not (purpose_values(asset.purpose) & wanted_purposes):
                continue
            if normalized_search and normalized_search not in asset.title.lower() and normalized_search not in asset.owner_user_id.lower():
                continue
            assets.append(asset)
        return sorted(assets, key=lambda asset: asset.asset_id, reverse=True)

    def list_published(self) -> list[CreativeAsset]:
        """Teacher-approved, organization-visible works across all organizations.

        Powers the anonymous demo gallery. This only enforces the publication
        state; callers decide which of those works actually have something to
        display. Kept here so the cross-process refresh is applied exactly once.
        """
        self._sync_from_storage()
        return [asset for asset in self._assets.values() if is_published(asset)]

    def list_showcase(self, organization_id: str, *, kind: str | None = None, limit: int = 24, sort: str = "featured", origin: str | None = None, subject: str | None = None, purpose: str | None = None) -> list[CreativeAsset]:
        self._sync_from_storage()
        wanted_origin = normalize_origin_filter(origin)
        wanted_subject = normalize_classification_filter(subject, WORK_SUBJECTS)
        wanted_purposes = normalize_purpose_filter(purpose)
        assets = [
            asset for asset in self._assets.values()
            if asset.organization_id == organization_id and is_published(asset)
            and (kind is None or kind == "all" or asset.kind == kind)
            and (wanted_origin is None or normalize_origin(asset.origin) == wanted_origin)
            and (wanted_subject is None or asset.subject == wanted_subject)
            and (not wanted_purposes or purpose_values(asset.purpose) & wanted_purposes)
        ]
        if sort == "newest":
            assets.sort(key=lambda asset: asset.asset_id, reverse=True)
        else:
            assets.sort(key=lambda asset: (not asset.featured, asset.asset_id), reverse=False)
        return assets[:limit]

    def list_organization(self, organization_id: str, *, include_deleted: bool = False) -> list[CreativeAsset]:
        """机构内全部作品（含草稿），富化统计与批量操作要用。

        既有的 ``list_for_review`` 只收「已提交」，``list_for_owner`` 只收一个人，
        都不足以回答「本机构还有几件作品没有封面」。这里刻意不加任何状态过滤，
        让调用方自己决定口径。
        """
        self._sync_from_storage()
        return [asset for asset in self._assets.values() if asset.organization_id == organization_id and (include_deleted or not asset.deleted_at)]

    def list_active(self) -> list[CreativeAsset]:
        """全平台未软删的作品，按 ``asset_id`` 升序（富化 worker 的 sweep 用）。"""
        self._sync_from_storage()
        return sorted((asset for asset in self._assets.values() if not asset.deleted_at), key=lambda asset: asset.asset_id)

    def list_deleted(self, organization_id: str, *, limit: int = 100, offset: int = 0) -> list[CreativeAsset]:
        """Trash listing of one organization, most recently deleted first.

        排序键是 ``(deleted_at, asset_id)``，同一秒删除的多件也有稳定次序，翻页不会漏。
        """
        self._sync_from_storage()
        assets = [asset for asset in self._assets.values() if asset.organization_id == organization_id and asset.deleted_at]
        assets.sort(key=lambda asset: (asset.deleted_at, asset.asset_id), reverse=True)
        start = max(0, offset)
        return assets[start:start + max(0, limit)]

    def list_expired(self, organization_id: str, before: str, *, limit: int = 1000) -> list[CreativeAsset]:
        """Trashed works whose ``deleted_at`` is at or before ``before`` (ISO-8601)."""
        self._sync_from_storage()
        assets = [asset for asset in self._assets.values() if asset.organization_id == organization_id and asset.deleted_at and asset.deleted_at <= before]
        assets.sort(key=lambda asset: (asset.deleted_at, asset.asset_id))
        return assets[:max(0, limit)]

    def _review(self, asset_id: str, organization_id: str, state: str, featured: bool) -> CreativeAsset:
        """低层写入：直接设置 ``review_state`` / ``featured``，**不做迁移合法性校验**。

        仅供测试夹具与内部使用；生产写入口一律经 ``AssetStateMachine``
        （``apps/api/app/projects/state_machine.py``），以杜绝绕过迁移合法性的
        直写路径（设计文档 3.4 / 3.5）。2026-11-06 由公开 ``review`` 收窄为私有。

        三态分离（2026-11-06）：``state == "approved"`` 时同步置 ``work_state = "submitted"``，
        因为「已审核通过」逻辑上必然经过「已提交」；测试夹具借此直接得到可被
        ``is_published`` 判定为对外的作品，无需逐个测试手动 submit。
        """
        asset = self.get(asset_id, organization_id)
        changes = {"review_state": state, "featured": featured}
        if state == "approved":
            changes["work_state"] = "submitted"
            if not asset.submitted_at:
                changes["submitted_at"] = _now()
        reviewed = replace(asset, **changes)
        self._assets[asset_id] = reviewed
        self._persist(reviewed)
        return reviewed

    def update_metadata(self, asset_id: str, organization_id: str, *, title: str | None = None, preview_url: str | None = None, cover_url: str | None = None, process_steps: tuple[str, ...] | None = None, grade_min: int | None = None, grade_max: int | None = None, visibility: str | None = None, is_example: bool | None = None, summary: str | None = None, summary_source: str | None = None, summary_locked: bool | None = None, cover_locked: bool | None = None, title_source: str | None = None, cover_source: str | None = None, subject: str | None = None, purpose: str | None = None) -> CreativeAsset:
        asset = self.get(asset_id, organization_id)
        updated = replace(
            asset,
            title=title if title is not None else asset.title,
            preview_url=preview_url if preview_url is not None else asset.preview_url,
            cover_url=cover_url if cover_url is not None else asset.cover_url,
            process_steps=process_steps if process_steps is not None else asset.process_steps,
            grade_min=grade_min if grade_min is not None else asset.grade_min,
            grade_max=grade_max if grade_max is not None else asset.grade_max,
            visibility=visibility if visibility is not None else asset.visibility,
            is_example=is_example if is_example is not None else asset.is_example,
            summary=summary if summary is not None else asset.summary,
            summary_source=summary_source if summary_source is not None else asset.summary_source,
            summary_locked=summary_locked if summary_locked is not None else asset.summary_locked,
            cover_locked=cover_locked if cover_locked is not None else asset.cover_locked,
            title_source=title_source if title_source is not None else asset.title_source,
            cover_source=cover_source if cover_source is not None else asset.cover_source,
            subject=subject.strip() if subject is not None else asset.subject,
            purpose=normalize_purpose(purpose) if purpose is not None else asset.purpose,
        )
        self._assets[asset_id] = updated
        self._persist(updated)
        return updated

    def apply_enrichment(self, asset_id: str, organization_id: str, **changes: object) -> CreativeAsset:
        """富化 worker 的唯一写回入口。

        只允许写入富化相关字段，**绝不**触碰 ``review_state`` / ``work_state`` /
        ``visibility``——封面或简介生成失败不能阻塞审核与上墙。

        ``title`` 从 2026-11 起在白名单里：兜底标题（「未命名网页作品」）由 AI 在简介
        任务里就地换掉，写回时只动 ``title`` 与 ``title_source``，且只能从
        ``fallback`` 改成 ``ai``（判定在 ``EnrichmentService._maybe_generate_title``）。
        """
        allowed = {"summary", "summary_source", "cover_url", "cover_source", "cover_prompt", "cover_locked", "summary_locked", "title", "title_source", "cover_error"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"unsupported enrichment fields: {sorted(unknown)}")
        asset = self.get(asset_id, organization_id)
        updated = replace(asset, **changes)  # type: ignore[arg-type]
        self._assets[asset_id] = updated
        self._persist(updated)
        return updated

    def soft_delete(self, asset_id: str, organization_id: str, *, actor_id: str = "", reason: str = "", at: str | None = None) -> CreativeAsset:
        """Moves a work into the trash by stamping the three delete markers.

        Nothing else is touched: the artifact file, the showcase media, the
        deployment records, the interactions and the html versions all stay
        exactly where they are so ``restore`` is lossless.
        """
        asset = self.get(asset_id, organization_id)
        trashed = replace(asset, deleted_at=at or _now(), deleted_by=actor_id.strip(), deleted_reason=reason.strip()[:200])
        self._assets[asset_id] = trashed
        self._persist(trashed)
        return trashed

    def restore(self, asset_id: str, organization_id: str) -> CreativeAsset:
        """Brings a trashed work back. Restoring a live work is a no-op."""
        asset = self.get(asset_id, organization_id, include_deleted=True)
        if not asset.deleted_at:
            return asset
        restored = replace(asset, deleted_at="", deleted_by="", deleted_reason="")
        self._assets[asset_id] = restored
        self._persist(restored)
        return restored

    def delete(self, asset_id: str, organization_id: str) -> None:
        """Irreversibly removes the asset row (used by the purge endpoint only)."""
        self.get(asset_id, organization_id, include_deleted=True)
        del self._assets[asset_id]
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("delete from creative_assets where asset_id = ?", (asset_id,))


class PostgresCreativeAssetCatalog(CreativeAssetCatalog):
    """Shared artwork catalog for API instances and generation workers."""

    def __init__(self, database_url: str) -> None:
        super().__init__()
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL asset catalog requires psycopg") from exc
        self._psycopg = psycopg
        self._database_url = database_url
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("""create table if not exists runtime_creative_assets (
                asset_id text primary key, project_id text not null, organization_id text not null,
                owner_user_id text not null, kind text not null, title text not null, preview_url text not null,
                prompt text not null, review_state text not null, featured boolean not null,
                cover_url text not null default '', process_steps jsonb not null default '[]'::jsonb,
                grade_min integer not null default 3, grade_max integer not null default 6,
                visibility text not null default 'organization', is_example boolean not null default false, lyrics text not null default '', duration_seconds integer, content text not null default '', version_id text not null default '',
                deleted_at text not null default '', deleted_by text not null default '', deleted_reason text not null default '',
                origin text not null default 'student', origin_ref text not null default '',
                work_state text not null default 'draft', submitted_at text not null default '',
                submitted_by text not null default '', reviewed_version_id text not null default '',
                review_note text not null default '',
                summary text not null default '', summary_source text not null default '',
                cover_source text not null default 'none', cover_prompt text not null default '',
                cover_locked boolean not null default false, summary_locked boolean not null default false,
                title_source text not null default 'legacy', cover_error text not null default '',
                subject text not null default '', purpose text not null default '')""")
            cursor.execute("alter table runtime_creative_assets add column if not exists cover_url text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists process_steps jsonb not null default '[]'::jsonb")
            cursor.execute("alter table runtime_creative_assets add column if not exists grade_min integer not null default 3")
            cursor.execute("alter table runtime_creative_assets add column if not exists grade_max integer not null default 6")
            cursor.execute("alter table runtime_creative_assets add column if not exists visibility text not null default 'organization'")
            cursor.execute("alter table runtime_creative_assets add column if not exists is_example boolean not null default false")
            cursor.execute("alter table runtime_creative_assets add column if not exists lyrics text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists duration_seconds integer")
            cursor.execute("alter table runtime_creative_assets add column if not exists content text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists version_id text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists deleted_at text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists deleted_by text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists deleted_reason text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists origin text not null default 'student'")
            cursor.execute("alter table runtime_creative_assets add column if not exists origin_ref text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists work_state text not null default 'draft'")
            cursor.execute("alter table runtime_creative_assets add column if not exists submitted_at text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists submitted_by text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists reviewed_version_id text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists review_note text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists summary text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists summary_source text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists cover_source text not null default 'none'")
            cursor.execute("alter table runtime_creative_assets add column if not exists cover_prompt text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists cover_locked boolean not null default false")
            cursor.execute("alter table runtime_creative_assets add column if not exists summary_locked boolean not null default false")
            cursor.execute("alter table runtime_creative_assets add column if not exists title_source text not null default 'legacy'")
            cursor.execute("alter table runtime_creative_assets add column if not exists cover_error text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists subject text not null default ''")
            cursor.execute("alter table runtime_creative_assets add column if not exists purpose text not null default ''")
            # 与 SQLite 侧同一套启发式回填：只有教师上传接口写过 ``upload-`` 前缀的
            # project_id，所以这些行的来源就是 teacher_upload。条件里的
            # ``origin = 'student'`` 让这条语句可以每次启动重复执行而不重复改写。
            cursor.execute(
                "update runtime_creative_assets set origin = 'teacher_upload' "
                "where origin = 'student' and project_id like 'upload-%'"
            )
        self._refresh()

    def _connect_postgres(self):
        return self._psycopg.connect(self._database_url)

    def _refresh(self) -> None:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("select asset_id, project_id, organization_id, owner_user_id, kind, title, preview_url, prompt, review_state, featured, cover_url, process_steps, grade_min, grade_max, visibility, is_example, lyrics, duration_seconds, content, version_id, deleted_at, deleted_by, deleted_reason, origin, origin_ref, work_state, submitted_at, submitted_by, reviewed_version_id, review_note, summary, summary_source, cover_source, cover_prompt, cover_locked, summary_locked, title_source, cover_error, subject, purpose from runtime_creative_assets")
            rows = cursor.fetchall()
        self._assets = {str(row[0]): self._row_to_asset(row) for row in rows}

    @staticmethod
    def _row_to_asset(row) -> CreativeAsset:
        """Maps one runtime_creative_assets row (40 columns) onto CreativeAsset."""
        return CreativeAsset(
            asset_id=str(row[0]), project_id=str(row[1]), organization_id=str(row[2]), owner_user_id=str(row[3]),
            kind=row[4], title=str(row[5]), preview_url=str(row[6]), prompt=str(row[7]), review_state=str(row[8]),
            featured=bool(row[9]), cover_url=str(row[10]), process_steps=tuple(str(step) for step in row[11]),
            grade_min=int(row[12]), grade_max=int(row[13]), visibility=str(row[14]), is_example=bool(row[15]),
            lyrics=str(row[16] or ""), duration_seconds=row[17], content=str(row[18] or ""), version_id=str(row[19] or ""),
            deleted_at=str(row[20] or ""), deleted_by=str(row[21] or ""), deleted_reason=str(row[22] or ""),
            origin=normalize_origin(row[23]), origin_ref=str(row[24] or ""),
            work_state=str(row[25] or "draft"), submitted_at=str(row[26] or ""), submitted_by=str(row[27] or ""),
            reviewed_version_id=str(row[28] or ""), review_note=str(row[29] or ""),
            summary=str(row[30] or ""), summary_source=str(row[31] or ""),
            cover_source=str(row[32] or "none"), cover_prompt=str(row[33] or ""),
            cover_locked=bool(row[34]), summary_locked=bool(row[35]),
            title_source=str(row[36] or "legacy"), cover_error=str(row[37] or ""),
            subject=str(row[38] or ""), purpose=str(row[39] or ""),
        )

    def _persist(self, asset: CreativeAsset) -> None:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("""insert into runtime_creative_assets (
                asset_id, project_id, organization_id, owner_user_id, kind, title, preview_url, prompt, review_state,
                featured, cover_url, process_steps, grade_min, grade_max, visibility, is_example, lyrics, duration_seconds, content, version_id,
                deleted_at, deleted_by, deleted_reason, origin, origin_ref,
                work_state, submitted_at, submitted_by, reviewed_version_id, review_note,
                summary, summary_source, cover_source, cover_prompt, cover_locked, summary_locked, title_source, cover_error,
                subject, purpose
            ) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                on conflict(asset_id) do update set title=excluded.title, preview_url=excluded.preview_url,
                prompt=excluded.prompt, review_state=excluded.review_state, featured=excluded.featured,
                cover_url=excluded.cover_url, process_steps=excluded.process_steps, grade_min=excluded.grade_min,
                grade_max=excluded.grade_max, visibility=excluded.visibility, is_example=excluded.is_example, lyrics=excluded.lyrics, duration_seconds=excluded.duration_seconds, content=excluded.content, version_id=excluded.version_id,
                deleted_at=excluded.deleted_at, deleted_by=excluded.deleted_by, deleted_reason=excluded.deleted_reason,
                origin=excluded.origin, origin_ref=excluded.origin_ref,
                work_state=excluded.work_state, submitted_at=excluded.submitted_at, submitted_by=excluded.submitted_by, reviewed_version_id=excluded.reviewed_version_id, review_note=excluded.review_note,
                summary=excluded.summary, summary_source=excluded.summary_source, cover_source=excluded.cover_source,
                cover_prompt=excluded.cover_prompt, cover_locked=excluded.cover_locked, summary_locked=excluded.summary_locked,
                title_source=excluded.title_source, cover_error=excluded.cover_error,
                subject=excluded.subject, purpose=excluded.purpose""", (asset.asset_id, asset.project_id, asset.organization_id, asset.owner_user_id, asset.kind, asset.title, asset.preview_url, asset.prompt, asset.review_state, asset.featured, asset.cover_url, json.dumps(asset.process_steps), asset.grade_min, asset.grade_max, asset.visibility, asset.is_example, asset.lyrics, asset.duration_seconds, asset.content, asset.version_id, asset.deleted_at, asset.deleted_by, asset.deleted_reason, asset.origin, asset.origin_ref, asset.work_state, asset.submitted_at, asset.submitted_by, asset.reviewed_version_id, asset.review_note, asset.summary, asset.summary_source, asset.cover_source, asset.cover_prompt, asset.cover_locked, asset.summary_locked, asset.title_source, asset.cover_error, asset.subject, asset.purpose))

    def get(self, asset_id: str, organization_id: str, *, include_deleted: bool = False) -> CreativeAsset:
        self._refresh()
        return super().get(asset_id, organization_id, include_deleted=include_deleted)

    def find_any(self, asset_id: str) -> CreativeAsset | None:
        self._refresh()
        return super().find_any(asset_id)

    def list_for_owner(self, owner_user_id: str, organization_id: str) -> list[CreativeAsset]:
        self._refresh()
        return super().list_for_owner(owner_user_id, organization_id)

    def list_for_review(self, organization_id: str, **kwargs) -> list[CreativeAsset]:
        self._refresh()
        return super().list_for_review(organization_id, **kwargs)

    def list_published(self) -> list[CreativeAsset]:
        self._refresh()
        return [asset for asset in self._assets.values() if is_published(asset)]

    def list_showcase(self, organization_id: str, **kwargs) -> list[CreativeAsset]:
        self._refresh()
        return super().list_showcase(organization_id, **kwargs)

    def list_organization(self, organization_id: str, **kwargs) -> list[CreativeAsset]:
        self._refresh()
        return super().list_organization(organization_id, **kwargs)

    def list_active(self) -> list[CreativeAsset]:
        self._refresh()
        return super().list_active()

    def list_deleted(self, organization_id: str, **kwargs) -> list[CreativeAsset]:
        self._refresh()
        return super().list_deleted(organization_id, **kwargs)

    def list_expired(self, organization_id: str, before: str, **kwargs) -> list[CreativeAsset]:
        self._refresh()
        return super().list_expired(organization_id, before, **kwargs)

    def delete(self, asset_id: str, organization_id: str) -> None:
        self.get(asset_id, organization_id, include_deleted=True)
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("delete from runtime_creative_assets where asset_id = %s", (asset_id,))
        self._assets.pop(asset_id, None)
