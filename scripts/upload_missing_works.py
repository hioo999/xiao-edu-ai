"""补传 2 个缺失的游戏到作品展示墙 + 清理 1 条重复记录（生产容器内执行）。

背景（2026-11-15）：
* 磁盘上 19 个成品小游戏，核对生产库后 17 个已在展示墙，缺 2 个：
  「植物大战僵尸·阳光种植大作战」「植物大战僵尸·全学段数学大作战」。
* 这 2 件要求有封面有简介。封面用本地 Chrome 截的首屏（零 token），
  简介是照作品内容写实写的；两者都锁定（cover_locked/summary_locked=1），
  防止 enrichment worker 用 AI 结果覆盖。
* 另外「植物大战僵尸·一年级数学大作战 3D增强版」有 2 条重复，删掉 1 条。

执行环境：生产 api 容器内（PYTHONPATH=/app，能 import apps.api）。
* 用 CreativeAssetCatalog + CreativeAssetStateMachine（应用自身逻辑），
  不直连 SQL 造行，避免漏字段 / 状态机不一致。
* 幂等：按标题查重，已存在则跳过，重复执行不会多造。
* 默认 dry-run 只打印；--confirm 才真正写库 + 落封面文件。

用法（容器内）::

    python /app/scripts/upload_missing_works.py --data-root /data --dry-run
    python /app/scripts/upload_missing_works.py --data-root /data --confirm
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

# 应用自身模块（容器内 PYTHONPATH 已含 /app）
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.state_machine import AssetStateMachine

ORG_ID = "org-001"
OWNER_ID = "student-ohliang1"          # 与现有 58 件保持一致
ACTOR_ID = "admin-ops"                 # 操作人标记（审计用）

# 标题用展示墙规范名（·分隔，与现有命名一致）
WORKS = (
    {
        "title": "植物大战僵尸·阳光种植大作战",
        "source_filename": "植物大战僵尸_阳光种植大作战_1-9年级.html",
        "cover_prefix": "cover-sunshine",   # 在 --covers 目录里按前缀找唯一 .webp
        "subject": "数学",
        "purpose": "游戏互动",
        "summary": (
            "孩子把数学练习做成了植物大战僵尸式的种植闯关：先选年级和练习内容，"
            "再选难度与答题节奏，答对题目才能种下阳光、推进防线。页面里有年级选择、"
            "内容选择、难度和节奏设置，把 1-9 年级的口算练习包进熟悉的游戏情境里，"
            "适合用来练速度，也方便不同水平的孩子分级挑战。"
        ),
    },
    {
        "title": "植物大战僵尸·全学段数学大作战",
        "source_filename": "植物大战僵尸_全学段数学大作战_1-9年级.html",
        "cover_prefix": "cover-math",
        "subject": "数学",
        "purpose": "游戏互动",
        "summary": (
            "这是一个把全学段数学题做成植物大战僵尸闯关的网页作品。进入后先在游戏"
            "配置弹窗里选好年级段和题目范围，再用答题来部署植物、抵挡僵尸进攻。题目"
            "覆盖小学到初中的多个学段，界面保留了大作战系列的分关与计分，让孩子在"
            "熟悉的游戏节奏里分级练习计算。"
        ),
    },
)

# 要清理的重复标题：库里存在多条时保留最早一条，其余删除（软删除）
DUP_TITLE = "植物大战僵尸·一年级数学大作战 3D增强版"


def find_cover(covers_dir: Path, prefix: str) -> Path | None:
    """在封面目录里按前缀找唯一的 .webp。"""
    hits = sorted(covers_dir.glob(f"{prefix}*.webp"))
    return hits[0] if len(hits) == 1 else None


def cover_dest_name(spec: dict) -> str:
    """封面落到 generated-assets，固定可预期名字（幂等）。"""
    return f"cover-{spec['cover_prefix'].replace('cover-', '')}-upload.webp"


def find_exact(catalog: CreativeAssetCatalog, title: str):
    hits = [a for a in catalog._assets.values()
            if a.organization_id == ORG_ID and a.title == title and not a.deleted_at]
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(description="补传缺失作品 + 清理重复（容器内）")
    ap.add_argument("--data-root", default="/data", help="数据卷根目录")
    ap.add_argument("--covers", required=True, help="封面文件所在目录（宿主机传进来的 /tmp 目录）")
    ap.add_argument("--htmls", required=True, help="两个 HTML 源文件所在目录")
    ap.add_argument("--confirm", action="store_true", help="真正写库；不带则 dry-run")
    args = ap.parse_args()

    data_root = Path(args.data_root)
    db_path = data_root / "platform.db"
    generated_dir = data_root / "generated-assets"
    covers_dir = Path(args.covers)
    htmls_dir = Path(args.htmls)

    os.environ["PLATFORM_DB_PATH"] = str(db_path)
    os.environ["GENERATED_ASSET_STORAGE_PATH"] = str(generated_dir)

    import sqlite3
    # 检查列是否已迁移（必须先于 catalog 构造：生产库由 api 启动迁移，这里只读确认）
    if db_path.exists():
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as con:
            cols = {r[1] for r in con.execute("pragma table_info(creative_assets)")}
        if "subject" not in cols or "purpose" not in cols:
            print("ERROR: 库里还没有 subject/purpose 列，先部署新版 api 再跑。", file=sys.stderr)
            return 2

    # 关键：必须显式传 storage_path，否则是无盘的内存 catalog，写库不落盘！
    catalog = CreativeAssetCatalog(str(db_path))
    machine = AssetStateMachine(catalog)

    print(f"mode={'CONFIRM 写库' if args.confirm else 'DRY-RUN 预览'}")
    print(f"DB={db_path}  generated={generated_dir}")
    print("=" * 72)

    # --- 1. 上传 2 件 ---
    for spec in WORKS:
        title = spec["title"]
        existing = find_exact(catalog, title)
        if existing:
            print(f"[跳过] 已存在（{len(existing)} 条）：{title}")
            continue
        html_src = htmls_dir / spec["source_filename"]
        cover_src = find_cover(covers_dir, spec["cover_prefix"])
        if not html_src.exists():
            print(f"[错误] 缺少 HTML：{html_src}", file=sys.stderr)
            return 3
        if cover_src is None:
            print(f"[错误] 封面目录 {covers_dir} 里找不到唯一的前缀 {spec['cover_prefix']}*.webp", file=sys.stderr)
            return 3
        html_bytes = html_src.read_bytes()
        cover_name = cover_dest_name(spec)
        cover_url = f"/generated-assets/{cover_name}"
        print(f"[上传] {title}")
        print(f"        HTML {len(html_bytes)}B  cover={cover_url}(src={cover_src.name})  subject={spec['subject']} purpose={spec['purpose']}")
        if not args.confirm:
            continue

        # 封面文件落到 generated-assets
        generated_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cover_src, generated_dir / cover_name)

        # 用应用自身逻辑 create → submit → approve（一次上墙）
        asset = catalog.create(
            project_id=f"upload-repair-{os.urandom(4).hex()}",
            organization_id=ORG_ID,
            owner_user_id=OWNER_ID,
            kind="webpage",
            title=title,
            preview_url="",
            prompt="",
            content=html_bytes.decode("utf-8", errors="replace"),
            cover_url=cover_url,
            cover_source="manual",
            cover_locked=True,           # 锁定，防 enrichment 覆盖
            summary=spec["summary"],
            summary_source="manual",
            summary_locked=True,         # 锁定，防 enrichment 覆盖
            title_source="manual",
            subject=spec["subject"],
            purpose=spec["purpose"],
            origin="teacher_upload",
            origin_ref=spec["source_filename"],
        )
        submitted = machine.submit(asset, actor_id=ACTOR_ID)
        approved = machine.approve(submitted, reviewed_version_id=asset.version_id, featured=True, actor_id=ACTOR_ID)
        print(f"        -> {approved.asset_id}  review={approved.review_state} featured={approved.featured}")

    # --- 2. 清理重复 ---
    dups = find_exact(catalog, DUP_TITLE)
    print("-" * 72)
    if len(dups) <= 1:
        print(f"[跳过清理] 「{DUP_TITLE}」只有 {len(dups)} 条，无需处理。")
    else:
        # 保留 created 最早（asset_id 序也不严格等于时间，但库里按 rowid 插入序可靠）
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as con:
            order = {r[0]: r[1] for r in con.execute(
                "select asset_id, rowid from creative_assets where title = ?", (DUP_TITLE,))}
        keep = min(dups, key=lambda a: order.get(a.asset_id, 10**9))
        print(f"[清理重复] 「{DUP_TITLE}」共 {len(dups)} 条，保留 {keep.asset_id}")
        for a in dups:
            if a.asset_id == keep.asset_id:
                continue
            print(f"        [软删除] {a.asset_id}")
            if args.confirm:
                # 软删：打 deleted_at/reason，可恢复；指纹含 deleted_at，API 会感知并下墙。
                from datetime import datetime, timezone
                stamp = datetime.now(timezone.utc).isoformat()
                with sqlite3.connect(str(db_path)) as con:
                    con.execute(
                        "update creative_assets set deleted_at = ?, deleted_by = ?, deleted_reason = ? "
                        "where asset_id = ? and (deleted_at is null or deleted_at = '')",
                        (stamp, ACTOR_ID, "duplicate of 3D增强版 (cleanup 2026-11-15)", a.asset_id),
                    )
                print(f"                soft-deleted at {stamp}")

    print("=" * 72)
    print("完成（DRY-RUN，未写库）" if not args.confirm else "完成（已写库）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
