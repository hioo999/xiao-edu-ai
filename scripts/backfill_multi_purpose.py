"""给存量作品补用途多标签 + 审核待审作品上墙（生产容器内执行）。

2026-11-15 用途改多标签（方案 A：逗号分隔）后的存量处理：
1) 按标题给明显跨类的作品追加第二个用途标签（规则保守，一眼可定的才补）；
   追加时保留原用途，去重，不改学科。
2) 把 pending 作品 approve 上墙；跳过标题含明显测试字样「验收测试」的 3 件
   （这些是上线验收数据，不该出现在展示墙），单独报告留给人工决定。

执行环境：生产 api 容器内（PYTHONPATH=/app）。
* 用 CreativeAssetCatalog + AssetStateMachine（应用自身逻辑）。
* 幂等：标签已含则不重复加；已 approve 的不再审。
* 默认 dry-run；--confirm 才写库。

用法（容器内）::
    python /app/scripts/backfill_multi_purpose.py --data-root /data
    python /app/scripts/backfill_multi_purpose.py --data-root /data --confirm
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.state_machine import AssetStateMachine

ORG_ID = "org-001"
ACTOR_ID = "admin-ops"

# 标题（精确匹配）→ 要追加的用途标签。规则保守，只补一眼可定的跨类。
EXTRA_PURPOSE_BY_TITLE: dict[str, str] = {
    "西游记81难剧本闯关": "故事剧场",
    "唤醒沉睡千年的声音·埙的故事·互动闯关": "科普探究",
    "海底世界网页": "科普探究",
    "神笔画彩虹": "故事剧场",
    "魔法书翻开": "故事剧场",
    "森林城堡亮灯": "故事剧场",
    "世说新语": "知识学习",
    "古诗文旅行": "知识学习",
    "水浒外传": "知识学习",
    "小蝌蚪找妈妈·池塘探险剧场": "绘本漫画",
    "玉兔登月记": "科普探究",
    "飞天梦·时间轴宣讲卡": "科普探究",
}

# 标题含这些字样的 pending 作品跳过审核（上线验收测试数据）
SKIP_REVIEW_KEYWORDS = ("验收测试", "上线验收")


def main() -> int:
    ap = argparse.ArgumentParser(description="存量补用途多标签 + 审核待审作品")
    ap.add_argument("--data-root", default="/data")
    ap.add_argument("--confirm", action="store_true")
    args = ap.parse_args()

    data_root = Path(args.data_root)
    db_path = data_root / "platform.db"
    os.environ["PLATFORM_DB_PATH"] = str(db_path)
    catalog = CreativeAssetCatalog(str(db_path))
    machine = AssetStateMachine(catalog)

    print(f"mode={'CONFIRM' if args.confirm else 'DRY-RUN'}")
    print(f"DB={db_path}")
    print("=" * 72)

    # --- 1. 补用途多标签 ---
    print("【用途补标签】")
    changed = 0
    for asset in list(catalog._assets.values()):
        extra = EXTRA_PURPOSE_BY_TITLE.get(asset.title)
        if not extra or asset.organization_id != ORG_ID or asset.deleted_at:
            continue
        owned = [p.strip() for p in asset.purpose.split(",") if p.strip()]
        if extra in owned:
            print(f"  [跳过] {asset.title} 已含「{extra}」")
            continue
        new_purpose = ",".join(owned + [extra])
        print(f"  [补] {asset.title}: 「{asset.purpose}」→「{new_purpose}」")
        changed += 1
        if args.confirm:
            catalog.update_metadata(asset.asset_id, ORG_ID, purpose=new_purpose)
    print(f"  共需补 {changed} 件")

    # --- 2. 审核 pending（跳过测试数据）---
    print("-" * 72)
    print("【审核待审作品上墙】")
    pending = [a for a in catalog._assets.values()
               if a.organization_id == ORG_ID and not a.deleted_at and a.review_state == "pending"]
    approved = 0
    skipped = 0
    for asset in sorted(pending, key=lambda a: a.title):
        if any(kw in asset.title for kw in SKIP_REVIEW_KEYWORDS):
            print(f"  [跳过-测试数据] {asset.title} ({asset.asset_id})")
            skipped += 1
            continue
        print(f"  [审核通过] {asset.title} ({asset.asset_id})  cover={bool(asset.cover_url)} summary={bool(asset.summary)}")
        if args.confirm:
            try:
                submitted = asset if asset.work_state == "submitted" else machine.submit(asset, actor_id=ACTOR_ID)
                machine.approve(submitted, featured=False, actor_id=ACTOR_ID)
            except Exception as exc:
                print(f"      [失败] {type(exc).__name__}: {exc}")
        approved += 1
    print(f"  共审核 {approved} 件，跳过测试数据 {skipped} 件")
    print("=" * 72)
    print("完成（DRY-RUN，未写库）" if not args.confirm else "完成（已写库）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
