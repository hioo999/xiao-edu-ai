"""一次性存量回填：给既有 creative_assets 补「标题 / 简介 / 封面排队」。

背景（设计 T16）：富化子系统（自动封面 + 一句话简介）上线前，库里那批作品
``summary`` 为空、``cover_url`` 为空、标题还带着文件名编号。如果不回填，
展厅里会出现「58 件作品全都没有简介」的第一印象——这比缺封面更难解释。

三类工作**刻意分开处理**，因为它们的成本完全不同：

======================  ======================================  ============================
工作                    脚本内做什么                             为什么
======================  ======================================  ============================
标题规范化              直接 ``UPDATE`` 两列（title/title_source）  纯本地字符串计算，零成本，立刻可见
简介（模板兜底）        直接 ``UPDATE`` 两列（summary/source）      避免展厅 58 件全空；AI 版由 worker 升级
封面 / AI 简介         只往 ``asset_enrichment_jobs`` 入队          受日上限约束，不能阻塞脚本，交给 worker
======================  ======================================  ============================

硬约束（对齐设计 K14 与 tri-state 回填脚本的既有约定）：

* **幂等**：挑件条件全部是「状态判断」，不看时间。重复执行必然 no-op。
* **只写该写的列**：只 ``UPDATE`` ``title`` / ``title_source`` / ``summary`` /
  ``summary_source``；绝不整行回写，绝不碰 ``review_state`` / ``work_state`` /
  ``visibility`` / ``deleted_at`` / ``prompt`` / ``content`` / ``preview_url``。
* **不碰回收站**：``deleted_at`` 非空的行一律跳过（报告里单独计数）。
* **尊重锁定**：``cover_locked`` / ``summary_locked`` 为真的件不排队、不覆盖。
* **不调供应商**：脚本只入队，一张图都不生成；没有模型时队列会自己判失败，
  脚本不因此报错、也不重试。
* **默认 dry-run**：不带 ``--confirm`` 只打印将要做的变更，一个字都不写库。

用法（用 API 的虚拟环境运行，脚本会用到 app 侧的模板/规范化逻辑）::

    # 只看会改什么（默认，安全）
    cd apps/api && uv run python ../scripts/backfill_work_enrichment.py --db ../var/platform.db

    # 只处理清单里的作品，最多 20 件
    cd apps/api && uv run python ../scripts/backfill_work_enrichment.py \\
        --db ../var/platform.db --asset-ids-file /tmp/ids.txt --limit 20

    # 真正写库
    cd apps/api && uv run python ../scripts/backfill_work_enrichment.py --db ../var/platform.db --confirm
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import os
from pathlib import Path
import sqlite3
import sys
from typing import Iterable, Sequence

# 允许 `python scripts/backfill_work_enrichment.py` 直接运行（把仓库根加入 sys.path）。
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

try:  # pragma: no cover - 只影响误用系统 python 时的提示文案
    from apps.api.app.projects.enrichment import prompts as enrichment_prompts
    from apps.api.app.projects.enrichment.jobs import EnrichmentJobStore
    from apps.api.app.projects.title_normalizer import (
        clean_filename,
        looks_like_creation_prompt,
        looks_like_filename,
        normalize_title,
    )
except ModuleNotFoundError as error:  # 富化包会连带导入 httpx 等 API 依赖
    print(
        f"缺少依赖 {error.name}：请在 API 的虚拟环境下运行，例如\n"
        "  cd apps/api && uv run python ../scripts/backfill_work_enrichment.py --db ../var/platform.db",
        file=sys.stderr,
    )
    raise SystemExit(2)

#: 模板兜底简介的来源标记；worker 之后用 AI 文案覆盖时会改成 ``ai``。
SUMMARY_SOURCE_TEMPLATE = "template"
#: 封面来源为 ``none`` 才认为「确实没有封面」。
COVER_SOURCE_NONE = "none"
#: 入队维度。
KIND_COVER = "cover"
KIND_SUMMARY = "summary"
#: ``title_source`` 为人工时永不改写。
TITLE_SOURCE_MANUAL = "manual"

_CANDIDATE_COLUMNS = (
    "asset_id, organization_id, kind, title, title_source, summary, summary_locked, "
    "cover_url, cover_source, cover_locked, grade_min, deleted_at"
)


@dataclass(frozen=True)
class TitleChange:
    """一条待改标题。"""

    asset_id: str
    before: str
    after: str
    source: str


@dataclass(frozen=True)
class SummaryWrite:
    """一条待写的模板简介。"""

    asset_id: str
    text: str


@dataclass
class BackfillPlan:
    """一次运行的完整计划；dry-run 与真实执行共用同一份数据。"""

    scanned: int = 0
    trashed_skipped: int = 0
    title_changes: list[TitleChange] = field(default_factory=list)
    summary_writes: list[SummaryWrite] = field(default_factory=list)
    cover_enqueues: list[str] = field(default_factory=list)
    summary_enqueues: list[str] = field(default_factory=list)
    locked_skipped: list[str] = field(default_factory=list)
    filled_skipped: list[str] = field(default_factory=list)
    missing_ids: list[str] = field(default_factory=list)

    @property
    def skipped(self) -> int:
        return len(self.locked_skipped) + len(self.filled_skipped)

    def summary_line(self) -> str:
        return (
            f"扫描 {self.scanned} 件 / 标题待改 {len(self.title_changes)} / "
            f"简介待补 {len(self.summary_writes)} / 封面待入队 {len(self.cover_enqueues)} / "
            f"跳过（已锁定/已有值）{self.skipped}"
        )


def _load_asset_ids(path: str) -> list[str]:
    with open(path, "r", encoding="utf-8") as handle:
        return [line.strip() for line in handle if line.strip()]


def _existing_job_asset_ids(connection: sqlite3.Connection, kind: str) -> set[str]:
    """已经排过队（任意状态）的 asset_id。

    幂等的关键：只要这个维度上曾经入过队，脚本就不再重复排队。
    失败重试交给 worker 的 sweep 或管理端「重生成」按钮，不在回填脚本里做。
    """
    try:
        rows = connection.execute(
            "select distinct asset_id from asset_enrichment_jobs where kind = ?", (kind,)
        ).fetchall()
    except sqlite3.OperationalError:
        # 新库还没有作业表：视为「一条都没排过」。
        return set()
    return {str(row["asset_id"]) for row in rows}


def _count_trashed(
    connection: sqlite3.Connection, asset_ids: Sequence[str] | None
) -> int:
    sql = "select count(*) as total from creative_assets where coalesce(deleted_at, '') <> ''"
    params: list[object] = []
    if asset_ids is not None:
        ids = list(dict.fromkeys(asset_ids))
        if not ids:
            return 0
        placeholders = ", ".join("?" for _ in ids)
        sql += f" and asset_id in ({placeholders})"
        params.extend(ids)
    return int(connection.execute(sql, params).fetchone()["total"])


def _candidate_rows(
    connection: sqlite3.Connection, asset_ids: Sequence[str] | None
) -> list[sqlite3.Row]:
    """未软删的候选行；回收站在 SQL 层就排除掉，避免任何误写。"""
    sql = (
        f"select {_CANDIDATE_COLUMNS} from creative_assets "
        "where coalesce(deleted_at, '') = ''"
    )
    params: list[object] = []
    if asset_ids is not None:
        ids = list(dict.fromkeys(asset_ids))
        if not ids:
            return []
        placeholders = ", ".join("?" for _ in ids)
        sql += f" and asset_id in ({placeholders})"
        params.extend(ids)
    sql += " order by asset_id"
    return list(connection.execute(sql, params).fetchall())


def _title_change(row: sqlite3.Row) -> TitleChange | None:
    """按「状态判断」挑选待改标题。

    挑件条件 = ``title_source != 'manual'`` 且（``looks_like_filename(title)``
    **或** ``looks_like_creation_prompt(title)`` **或** ``clean_filename(title) != title``）。

    中间那截是 2026-11 新加的：线上有作品把「发给助手的一句需求」直接存成了标题
    （``做一个海底世界网页``、``AI 对话：帮我写一篇主题“我的妈妈”作文``），它们
    既不是机器名、清洗也不会掉字，前两半都判不出来。挑件条件必须与
    ``normalize_title`` 的判定同口径，否则规范化逻辑改了、脚本却还在按老口径漏件。

    第三截同样关键：``太阳系小网站_v2_final(1)``、``03_水的循环-最终版`` 这类标题
    既不是中文短名也不是英文机器名，``looks_like_filename`` 判不出来（中文、
    无标记、长度合法），但清洗确实会掉扩展名 / 版本号 / 下划线 / 日期 —— 它们
    正是用户在展厅里看到的「机器名」。只判前一半会让存量回填一件都不改。
    """
    title = str(row["title"] or "")
    if str(row["title_source"] or "") == TITLE_SOURCE_MANUAL:
        return None
    if not looks_like_filename(title) and not looks_like_creation_prompt(title) and clean_filename(title) == title:
        return None
    after, source = normalize_title(title)
    if not after or after == title:
        return None
    return TitleChange(str(row["asset_id"]), title, after, source)


def _template_summary_for(row: sqlite3.Row, title_for_summary: str) -> str:
    """与 worker 的降级路径保持同一口径：关键词取不出版本时按 kind 兜底。"""
    keyword = clean_filename(title_for_summary) or title_for_summary
    if looks_like_filename(keyword):
        keyword = enrichment_prompts.kind_noun(str(row["kind"] or ""))
    return enrichment_prompts.template_summary(
        kind=str(row["kind"] or ""), grade=int(row["grade_min"] or 3), keyword=keyword
    )


def _needs_template_summary(row: sqlite3.Row) -> bool:
    """简介为空且没有锁定 —— 只有这两个状态同时成立才写模板句。"""
    return not str(row["summary"] or "").strip() and not int(row["summary_locked"] or 0)


def _needs_cover(row: sqlite3.Row) -> bool:
    """三个状态同时成立才算「真的没有封面」。"""
    return (
        not str(row["cover_url"] or "").strip()
        and str(row["cover_source"] or COVER_SOURCE_NONE) == COVER_SOURCE_NONE
        and not int(row["cover_locked"] or 0)
    )


@dataclass(frozen=True)
class RowDecision:
    """一行候选的判定结果；plan 与 apply 都只看它，避免两处各写一套条件。"""

    row: sqlite3.Row
    change: TitleChange | None
    summary_text: str
    cover_pending: bool
    summary_job_pending: bool

    @property
    def has_work(self) -> bool:
        return bool(self.change or self.summary_text or self.cover_pending)


def plan_backfill(
    connection: sqlite3.Connection,
    *,
    asset_ids: Sequence[str] | None = None,
    limit: int | None = None,
) -> BackfillPlan:
    """构建回填计划，**不写库**。

    Args:
        connection: 已打开的 SQLite 连接（``row_factory`` 需为 ``sqlite3.Row``）。
        asset_ids: 若提供，只考虑清单内的作品。
        limit: 只处理前 N 件「有活可干」的作品（扫描与跳过统计仍覆盖全部候选）。

    Returns:
        计划对象；dry-run 直接打印它，真实执行照着它落库。
    """
    plan = BackfillPlan()
    rows = _candidate_rows(connection, asset_ids)
    plan.scanned = len(rows)
    plan.trashed_skipped = _count_trashed(connection, asset_ids)
    if asset_ids is not None:
        found = {str(row["asset_id"]) for row in rows}
        plan.missing_ids = [asset_id for asset_id in dict.fromkeys(asset_ids) if asset_id not in found]
    existing_cover_jobs = _existing_job_asset_ids(connection, KIND_COVER)
    existing_summary_jobs = _existing_job_asset_ids(connection, KIND_SUMMARY)

    decisions: list[RowDecision] = []
    for row in rows:
        asset_id = str(row["asset_id"])
        change = _title_change(row)
        title_for_summary = change.after if change else str(row["title"] or "")
        summary_missing = _needs_template_summary(row)
        cover_missing = _needs_cover(row)
        decision = RowDecision(
            row=row,
            change=change,
            summary_text=_template_summary_for(row, title_for_summary) if summary_missing else "",
            cover_pending=cover_missing and asset_id not in existing_cover_jobs,
            summary_job_pending=summary_missing and asset_id not in existing_summary_jobs,
        )
        if not decision.has_work:
            # 完全没事可做：区分「被锁住」与「本来就有值」，方便人工复核。
            if int(row["cover_locked"] or 0) or int(row["summary_locked"] or 0):
                plan.locked_skipped.append(asset_id)
            else:
                plan.filled_skipped.append(asset_id)
            continue
        decisions.append(decision)

    if limit is not None and limit >= 0:
        decisions = decisions[:limit]

    for decision in decisions:
        asset_id = str(decision.row["asset_id"])
        if decision.change is not None:
            plan.title_changes.append(decision.change)
        if decision.summary_text:
            plan.summary_writes.append(SummaryWrite(asset_id, decision.summary_text))
        if decision.summary_job_pending:
            plan.summary_enqueues.append(asset_id)
        if decision.cover_pending:
            plan.cover_enqueues.append(asset_id)
    return plan


def _organizations_for(connection: sqlite3.Connection, asset_ids: Sequence[str]) -> dict[str, str]:
    """asset_id → organization_id；入队时作业账本要记组织，供 worker 分模型。"""
    ids = list(dict.fromkeys(asset_id for asset_id in asset_ids if asset_id))
    if not ids:
        return {}
    placeholders = ", ".join("?" for _ in ids)
    rows = connection.execute(
        f"select asset_id, organization_id from creative_assets where asset_id in ({placeholders})",
        ids,
    ).fetchall()
    return {str(row["asset_id"]): str(row["organization_id"]) for row in rows}


def apply_backfill(
    connection: sqlite3.Connection,
    plan: BackfillPlan,
    *,
    jobs: EnrichmentJobStore,
    enqueue_ai_summary: bool = True,
) -> dict[str, int]:
    """按计划落库：先提交两列 UPDATE，再入队作业。

    顺序是刻意的——作品行先落盘，worker 即便立刻认领任务，读到的也是新标题。
    """
    for change in plan.title_changes:
        connection.execute(
            "update creative_assets set title = ?, title_source = ? where asset_id = ?",
            (change.after, change.source, change.asset_id),
        )
    for write in plan.summary_writes:
        connection.execute(
            "update creative_assets set summary = ?, summary_source = ? where asset_id = ?",
            (write.text, SUMMARY_SOURCE_TEMPLATE, write.asset_id),
        )
    connection.commit()

    organizations = _organizations_for(connection, [*plan.cover_enqueues, *plan.summary_enqueues])
    queued = 0
    deduplicated = 0
    for asset_id in plan.cover_enqueues:
        _job, dup = jobs.enqueue(asset_id, organizations.get(asset_id, ""), KIND_COVER)
        queued += 0 if dup else 1
        deduplicated += 1 if dup else 0
    if enqueue_ai_summary:
        for asset_id in plan.summary_enqueues:
            _job, dup = jobs.enqueue(asset_id, organizations.get(asset_id, ""), KIND_SUMMARY)
            queued += 0 if dup else 1
            deduplicated += 1 if dup else 0
    return {
        "titles_updated": len(plan.title_changes),
        "summaries_written": len(plan.summary_writes),
        "jobs_queued": queued,
        "jobs_deduplicated": deduplicated,
    }


def _print_plan(plan: BackfillPlan, *, confirm: bool) -> None:
    print("[统计] " + plan.summary_line())
    detail = []
    if plan.locked_skipped:
        detail.append(f"已锁定 {len(plan.locked_skipped)} 件")
    if plan.filled_skipped:
        detail.append(f"信息已齐 {len(plan.filled_skipped)} 件")
    if plan.trashed_skipped:
        detail.append(f"回收站跳过 {plan.trashed_skipped} 件")
    if plan.missing_ids:
        detail.append(f"清单里找不到 {len(plan.missing_ids)} 件")
    if detail:
        print("[明细] " + "、".join(detail))
    if not confirm:
        if plan.title_changes:
            print("[标题] 将执行：")
            for change in plan.title_changes:
                print(f"  - {change.asset_id}  「{change.before}」→「{change.after}」（title_source={change.source}）")
        if plan.summary_writes:
            print("[简介] 将写入模板句：")
            for write in plan.summary_writes:
                print(f"  - {write.asset_id}  「{write.text}」")
        if plan.cover_enqueues:
            print(f"[封面] 将入队 {len(plan.cover_enqueues)} 条 enrichment job（只入队，不调供应商）：")
            for asset_id in plan.cover_enqueues:
                print(f"  - {asset_id}")
        if plan.summary_enqueues:
            print(f"[AI 简介] 将入队 {len(plan.summary_enqueues)} 条 job，worker 有文字模型时把模板句升级为 AI 文案")


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="一次性回填存量作品的标题 / 模板简介 / 封面排队（默认 dry-run）"
    )
    parser.add_argument(
        "--db",
        "--sqlite-path",
        dest="db",
        default=os.getenv("PLATFORM_DB_PATH", "var/platform.db"),
        help="SQLite 数据库路径（默认读 PLATFORM_DB_PATH，其次 var/platform.db）",
    )
    parser.add_argument("--asset-ids-file", default=None, help="只处理清单内的 asset_id（每行一个）")
    parser.add_argument("--limit", type=int, default=None, help="最多处理多少件有活可干的作品")
    parser.add_argument(
        "--no-ai-summary",
        action="store_true",
        help="只写模板简介，不排 AI 简介任务（没有文字模型的部署建议加这个）",
    )
    parser.add_argument("--confirm", action="store_true", help="实际写库（默认仅打印将执行的操作）")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if not Path(args.db).exists():
        print(f"数据库不存在：{args.db}", file=sys.stderr)
        return 2
    asset_ids = _load_asset_ids(args.asset_ids_file) if args.asset_ids_file else None

    connection = sqlite3.connect(args.db, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        plan = plan_backfill(connection, asset_ids=asset_ids, limit=args.limit)
        _print_plan(plan, confirm=args.confirm)
        if not args.confirm:
            print("[dry-run] 未指定 --confirm，未写库。确认无误后加 --confirm 执行。")
            return 0
        report = apply_backfill(
            connection,
            plan,
            jobs=EnrichmentJobStore(args.db),
            enqueue_ai_summary=not args.no_ai_summary,
        )
        print(f"[已执行] {report}")
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
