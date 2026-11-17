"""给 3 件视频作品补封面（容器内执行，零 token）。

这 3 件 video 作品 preview_url 指向 /samples/*.mp4，历史上没生成封面。
封面从视频中间帧截取（本地 ffmpeg），转 webp 落到 generated-assets，
再用应用自身 catalog.update_metadata 回写 cover_url/cover_source/cover_locked。
只动这 3 个封面字段，不碰简介/分类/审核态。

幂等：cover_url 已有值则跳过。默认 dry-run，--confirm 才写。

用法（容器内 /app）::
    python3 /tmp/vid-cover/fill_video_covers.py --data-root /data --covers /tmp/vid-cover --dry-run
    python3 /tmp/vid-cover/fill_video_covers.py --data-root /data --covers /tmp/vid-cover --confirm
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from apps.api.app.projects.catalog import CreativeAssetCatalog

ORG_ID = "org-001"
# asset_id -> (封面前缀, 标题)  —— 与 /samples/<前缀>.mp4 对应
TARGETS = (
    ("asset-8500c4bab554", "magic-brush", "神笔画彩虹"),
    ("asset-94843d1680e0", "magic-book", "魔法书翻开"),
    ("asset-e85dc04ad5be", "forest-castle", "森林城堡亮灯"),
)


def dest_name(tag: str) -> str:
    return f"cover-video-{tag}.webp"


def main() -> int:
    ap = argparse.ArgumentParser(description="补视频作品封面")
    ap.add_argument("--data-root", default="/data")
    ap.add_argument("--covers", required=True, help="封面 webp 所在目录")
    ap.add_argument("--confirm", action="store_true")
    args = ap.parse_args()

    data_root = Path(args.data_root)
    db_path = data_root / "platform.db"
    generated_dir = data_root / "generated-assets"
    covers_dir = Path(args.covers)
    os.environ["PLATFORM_DB_PATH"] = str(db_path)
    os.environ["GENERATED_ASSET_STORAGE_PATH"] = str(generated_dir)

    catalog = CreativeAssetCatalog(str(db_path))  # 必须显式传路径，否则内存模式不落盘
    print(f"mode={'CONFIRM' if args.confirm else 'DRY-RUN'}  DB={db_path}")
    print("=" * 60)
    for asset_id, tag, title in TARGETS:
        src = covers_dir / f"cover-{tag}.webp"
        if not src.exists():
            print(f"[错误] 缺封面 {src}", file=sys.stderr)
            return 3
        try:
            asset = catalog.get(asset_id, ORG_ID, include_deleted=True)
        except KeyError:
            print(f"[跳过] 库里无 {asset_id} ({title})", file=sys.stderr)
            continue
        if asset.cover_url:
            print(f"[跳过] {title} 已有封面 {asset.cover_url}")
            continue
        cover_url = f"/generated-assets/{dest_name(tag)}"
        print(f"[补封面] {title} ({asset_id}) -> {cover_url} (src={src.name}, {src.stat().st_size}B)")
        if args.confirm:
            generated_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, generated_dir / dest_name(tag))
            updated = catalog.update_metadata(
                asset_id, ORG_ID,
                cover_url=cover_url,
                cover_source="manual",
                cover_locked=True,
            )
            print(f"         写入后 cover_url={updated.cover_url}")
    print("=" * 60)
    print("完成（DRY-RUN 未写库）" if not args.confirm else "完成（已写库）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
