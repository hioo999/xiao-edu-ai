"""一次性存量回填：给 50 件既有 creative_assets 补三态创作态。

背景（docs/plans/2026-11-06-asset-tri-state-and-version-review-design.md 第五章）：
- 三态分离新增 ``work_state``（创作态）与 ``review_state``（审核态）正交。
- 存量 50 件作品在加列前没有 ``work_state``，加列 DDL 给默认值 ``draft``。
- D3 拍板：存量 50 件**全部回填 ``submitted``**（保守，保持现状可见性不变），
  ``review_state`` 原值保留，``reviewed_version_id`` 全部留空（真实库
  ``html_versions`` / ``html_projects`` 均为 0 行，不造版本行）。

脚本约束（对齐设计 5.3 的「原则」与 K14）：
- 纯 ``UPDATE``，不 ``INSERT``、不 ``DELETE``、不改主键，绝不造版本行。
- 幂等：只写 ``work_state = 'draft'``（未回填默认）的行；回填后变成 ``submitted``，
  重复执行不会再次命中，也不动学生新建的合法草稿（见下方说明）。
- 容忍版本表为空：B3 / B4 在空表上是 no-op，不得因此抛错或改写成 ``INSERT``。
- 不自动改生产账目：CLI 默认 dry-run，必须显式 ``--confirm`` 才写库。

幂等/安全说明：条件 ``where work_state = 'draft'`` 会把「未回填的存量行」与
「学生新建的草稿」都视为待回填。本脚本按设计定位为**一次性人工触发**操作，
不应反复执行。若需对特定行回灌，传入 ``--asset-ids-file`` 显式圈定范围，
此时只处理清单内且仍为 ``draft`` 的行，进一步避免误伤新草稿。
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from typing import Iterable


def backfill(
    connection: sqlite3.Connection,
    *,
    asset_ids: Iterable[str] | None = None,
    batch_marker: str = "",
) -> dict[str, int]:
    """对存量 creative_assets 执行三态回填（纯 UPDATE，幂等）。

    Args:
        connection: 已打开的 SQLite 连接（生产为 ``var/platform.db``）。
        asset_ids: 若提供，仅回填清单内且仍为 ``draft`` 的行；否则回填全部 ``draft`` 行。
        batch_marker: 写回 ``submitted_at`` 的批次标记（用于审计 / 回退溯源）。

    Returns:
        回填报告：受影响的行数等。
    """
    # B2：回填 work_state = 'submitted'（D3 全量），review_state 原值保留。
    if asset_ids is not None:
        ids = list(asset_ids)
        if not ids:
            b2_updated = 0
        else:
            placeholders = ", ".join("?" for _ in ids)
            cursor = connection.execute(
                f"update creative_assets set work_state = 'submitted', submitted_at = ? "
                f"where work_state = 'draft' and asset_id in ({placeholders})",
                [batch_marker, *ids],
            )
            b2_updated = cursor.rowcount
    else:
        cursor = connection.execute(
            "update creative_assets set work_state = 'submitted', submitted_at = ? "
            "where work_state = 'draft'",
            [batch_marker],
        )
        b2_updated = cursor.rowcount

    # B3：回填 reviewed_version_id（真实库 0 行命中 → 全部留空；绝不造版本行）。
    # 仅对 kind='webpage' 且 version_id 非空、且 html_versions 中确实存在该版本的资产写入同值。
    b3_updated = 0
    orphan_version_ids = connection.execute(
        "select asset_id, version_id from creative_assets "
        "where work_state = 'submitted' and kind = 'webpage' and version_id <> '' "
        "and reviewed_version_id = ''"
    ).fetchall()
    for asset_id, version_id in orphan_version_ids:
        exists = connection.execute(
            "select 1 from html_versions where version_id = ?", (version_id,)
        ).fetchone()
        if exists:
            connection.execute(
                "update creative_assets set reviewed_version_id = ? where asset_id = ?",
                (version_id, asset_id),
            )
            b3_updated += 1

    # B4：回填 html_versions.review_state（真实库 0 行 → 空操作；脚本须容忍空表）。
    # 依据：该 version_id 是否被任一 approved 资产引用 → approved，否则 draft。
    b4_updated = 0
    version_rows = connection.execute("select version_id from html_versions").fetchall()
    if version_rows:
        approved_ids = {
            row[0]
            for row in connection.execute(
                "select reviewed_version_id from creative_assets "
                "where review_state = 'approved' and reviewed_version_id <> ''"
            ).fetchall()
        }
        for (version_id,) in version_rows:
            target = "approved" if version_id in approved_ids else "draft"
            cursor = connection.execute(
                "update html_versions set review_state = ? where version_id = ? and review_state = ''",
                (target, version_id),
            )
            b4_updated += cursor.rowcount

    connection.commit()
    return {
        "work_state_submitted": b2_updated,
        "reviewed_version_id_backfilled": b3_updated,
        "html_versions_review_state_backfilled": b4_updated,
    }


def validate(connection: sqlite3.Connection) -> dict[str, object]:
    """B5 校验：返回关键不变量，供调用方断言。

    校验项（设计 5.3 B5）：
    ① creative_assets 行数不变（调用方对比 B0 快照）。
    ② work_state 无空值且全部覆盖（draft/submitted）。
    ③ review_state 分布与 B0 一致（脚本不碰 review_state，调用方对比）。
    ④ html_versions / html_projects 行数不变（真实库均为 0，不得出现新造行）。
    """
    total = connection.execute("select count(*) from creative_assets").fetchone()[0]
    draft = connection.execute(
        "select count(*) from creative_assets where work_state = 'draft'"
    ).fetchone()[0]
    submitted = connection.execute(
        "select count(*) from creative_assets where work_state = 'submitted'"
    ).fetchone()[0]
    empty_work_state = connection.execute(
        "select count(*) from creative_assets where work_state = ''"
    ).fetchone()[0]
    review_distribution = {
        row[0]: row[1]
        for row in connection.execute(
            "select review_state, count(*) from creative_assets group by review_state"
        ).fetchall()
    }
    html_versions_rows = connection.execute("select count(*) from html_versions").fetchone()[0]
    html_projects_rows = connection.execute("select count(*) from html_projects").fetchone()[0]
    return {
        "creative_assets_total": total,
        "work_state_draft": draft,
        "work_state_submitted": submitted,
        "work_state_empty": empty_work_state,
        "review_state_distribution": review_distribution,
        "html_versions_rows": html_versions_rows,
        "html_projects_rows": html_projects_rows,
    }


def _load_asset_ids(path: str) -> list[str]:
    with open(path, "r", encoding="utf-8") as handle:
        return [line.strip() for line in handle if line.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description="一次性回填 creative_assets 三态创作态")
    parser.add_argument("--sqlite-path", default=os.getenv("PLATFORM_DB_PATH", "var/platform.db"))
    parser.add_argument("--asset-ids-file", default=None, help="仅回填清单内的 asset_id（每行一个）")
    parser.add_argument("--batch-marker", default="tri-state-backfill-2026-11-07", help="写入 submitted_at 的批次标记")
    parser.add_argument("--confirm", action="store_true", help="实际写库（默认仅 dry-run 打印将执行的操作）")
    args = parser.parse_args()

    if not os.path.exists(args.sqlite_path):
        raise SystemExit(f"数据库不存在：{args.sqlite_path}")

    asset_ids = _load_asset_ids(args.asset_ids_file) if args.asset_ids_file else None
    with sqlite3.connect(args.sqlite_path) as connection:
        before = validate(connection)
        print("[B0 快照] 回填前：", before)
        if not args.confirm:
            print("[dry-run] 未指定 --confirm，仅预览。将执行：")
            print(f"  B2 回填 work_state=submitted 命中（draft 行）≈ {before['work_state_draft']}")
            print("  B3/B4 在真实库（版本表 0 行）为 no-op")
            print("  如需实际写库，请加 --confirm。")
            return
        report = backfill(connection, asset_ids=asset_ids, batch_marker=args.batch_marker)
        after = validate(connection)
        print("[回填报告]", report)
        print("[B5 校验] 回填后：", after)
        # 断言不变量：版本表行数不变、work_state 无空值。
        assert after["html_versions_rows"] == before["html_versions_rows"], "html_versions 行数被改变"
        assert after["html_projects_rows"] == before["html_projects_rows"], "html_projects 行数被改变"
        assert after["work_state_empty"] == 0, "存在 work_state 为空的行"
        print("[OK] 回填完成且校验通过。")


if __name__ == "__main__":
    main()
