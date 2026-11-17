"""把「盐线行动：雨港突围」的封面替换为游戏实机截图（容器内执行）。

用法（容器内）::
    python /app/scripts/replace_saltline_cover.py --data-root /data --cover /tmp/.../cover.webp
    python /app/scripts/replace_saltline_cover.py --data-root /data --cover /tmp/.../cover.webp --confirm
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from apps.api.app.projects.catalog import CreativeAssetCatalog

ORG_ID = "org-001"
ASSET_ID = "asset-1ff4ede928ef"
TITLE = "盐线行动：雨港突围"
COVER_NAME = "cover-saltline-ingame.webp"
COVER_URL = f"/generated-assets/{COVER_NAME}"


def main() -> int:
    ap = argparse.ArgumentParser(description="替换盐线行动封面为实机截图")
    ap.add_argument("--data-root", default="/data")
    ap.add_argument("--cover", required=True, help="新封面 webp 文件")
    ap.add_argument("--confirm", action="store_true")
    args = ap.parse_args()

    data_root = Path(args.data_root)
    db_path = data_root / "platform.db"
    generated_dir = data_root / "generated-assets"
    cover_src = Path(args.cover)
    if not cover_src.exists():
        print(f"[错误] 缺少封面：{cover_src}", file=sys.stderr)
        return 3

    os.environ["PLATFORM_DB_PATH"] = str(db_path)
    os.environ["GENERATED_ASSET_STORAGE_PATH"] = str(generated_dir)
    catalog = CreativeAssetCatalog(str(db_path))

    hits = [a for a in catalog._assets.values()
            if a.title == TITLE and a.organization_id == ORG_ID and not a.deleted_at]
    if len(hits) != 1:
        print(f"[错误] 按标题「{TITLE}」找到 {len(hits)} 条（应为 1）", file=sys.stderr)
        return 4
    asset = hits[0]
    asset_id = asset.asset_id
    print(f"  目标 asset_id = {asset_id}")

    print(f"mode={'CONFIRM' if args.confirm else 'DRY-RUN'}")
    print(f"  当前 cover_url = {asset.cover_url}")
    print(f"  新   cover_url = {COVER_URL}  (src={cover_src.name}, {cover_src.stat().st_size}B)")
    if not args.confirm:
        print("完成（DRY-RUN，未写库）")
        return 0

    generated_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cover_src, generated_dir / COVER_NAME)
    updated = catalog.update_metadata(
        asset_id, ORG_ID,
        cover_url=COVER_URL, cover_source="manual", cover_locked=True,
    )
    # 回读验证
    check = CreativeAssetCatalog(str(db_path))._assets.get(asset_id)
    print(f"  写回 cover_url = {updated.cover_url}  locked={updated.cover_locked}")
    print(f"  回读 cover_url = {check.cover_url}  locked={check.cover_locked}")
    print("完成（已写库）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
