"""上传「盐线行动：雨港突围」（Saltline FPS）到作品展示墙（生产容器内执行）。

背景（2026-11-15）：
* 用户提供浏览器 FPS 游戏 saltline-fable-5.2/index.html，要求加入作品展示墙。
* 封面用 Playwright 截的游戏标题画面（含港口场景背景 + SALTLINE 标题，零 token），
  简介照 README 写实写，并注明原作出处（开源作品，避免误当学生原创）。
* 封面与简介都锁定，防 enrichment worker 用 AI 结果覆盖。

执行环境：生产 api 容器内（PYTHONPATH=/app，能 import apps.api）。
* 用 CreativeAssetCatalog + CreativeAssetStateMachine（应用自身逻辑），不直连 SQL 造行。
* 幂等：按标题查重，已存在则跳过。
* 默认 dry-run 只打印；--confirm 才真正写库 + 落封面文件。

用法（容器内）::
    python /app/scripts/upload_saltline.py --data-root /data --covers /tmp/... --html /tmp/...
    python /app/scripts/upload_saltline.py --data-root /data --covers /tmp/... --html /tmp/... --confirm
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.state_machine import AssetStateMachine

ORG_ID = "org-001"
OWNER_ID = "student-ohliang1"
ACTOR_ID = "admin-ops"

TITLE = "盐线行动：雨港突围"
COVER_PREFIX = "cover-saltline"
SOURCE_FILENAME = "index.html"
SUBJECT = "综合"
PURPOSE = "游戏互动"
SUMMARY = (
    "一个在浏览器里实时生成的雨夜港口第一人称闯关游戏。玩家扮演突袭小队，"
    "要在无人机和机械犬的巡逻追击下切断三座失控的信号中继，再赶到小船撤离。"
    "场景、机械模型与音效全部由代码在浏览器里生成，无需下载素材。"
    "本作改编自 Claude Fable 5.2 生成的开源射击游戏《Saltline》"
    "（原作者 Felix Rieseberg），仅作教学展示与技术赏析，版权归原作者所有。"
)


def main() -> int:
    ap = argparse.ArgumentParser(description="上传盐线行动到展示墙（容器内）")
    ap.add_argument("--data-root", default="/data", help="数据卷根目录")
    ap.add_argument("--covers", required=True, help="封面文件所在目录")
    ap.add_argument("--html", required=True, help="单个 HTML 源文件或其所在目录")
    ap.add_argument("--confirm", action="store_true", help="真正写库；不带则 dry-run")
    args = ap.parse_args()

    data_root = Path(args.data_root)
    db_path = data_root / "platform.db"
    generated_dir = data_root / "generated-assets"
    covers_dir = Path(args.covers)
    html_arg = Path(args.html)
    html_src = html_arg if html_arg.is_file() else html_arg / SOURCE_FILENAME

    os.environ["PLATFORM_DB_PATH"] = str(db_path)
    os.environ["GENERATED_ASSET_STORAGE_PATH"] = str(generated_dir)

    import sqlite3
    if db_path.exists():
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as con:
            cols = {r[1] for r in con.execute("pragma table_info(creative_assets)")}
        if "subject" not in cols or "purpose" not in cols:
            print("ERROR: 库里还没有 subject/purpose 列，先部署新版 api 再跑。", file=sys.stderr)
            return 2

    # 必须显式传 storage_path，否则是无盘内存 catalog
    catalog = CreativeAssetCatalog(str(db_path))
    machine = AssetStateMachine(catalog)

    print(f"mode={'CONFIRM 写库' if args.confirm else 'DRY-RUN 预览'}")
    print(f"DB={db_path}  generated={generated_dir}")
    print("=" * 72)

    existing = [a for a in catalog._assets.values()
                if a.organization_id == ORG_ID and a.title == TITLE and not a.deleted_at]
    if existing:
        print(f"[跳过] 已存在（{len(existing)} 条）：{TITLE}")
        for a in existing:
            print(f"        {a.asset_id}")
        return 0

    covers = sorted(covers_dir.glob(f"{COVER_PREFIX}*.webp"))
    if len(covers) != 1:
        print(f"[错误] 封面目录 {covers_dir} 里找到 {len(covers)} 个 {COVER_PREFIX}*.webp（应恰好 1 个）", file=sys.stderr)
        return 3
    cover_src = covers[0]
    if not html_src.exists():
        print(f"[错误] 缺少 HTML：{html_src}", file=sys.stderr)
        return 3

    html_bytes = html_src.read_bytes()
    cover_name = f"cover-saltline-upload.webp"
    cover_url = f"/generated-assets/{cover_name}"
    print(f"[上传] {TITLE}")
    print(f"        HTML {len(html_bytes)}B  cover={cover_url}(src={cover_src.name})")
    print(f"        subject={SUBJECT} purpose={PURPOSE}")
    print(f"        summary={SUMMARY[:70]}...")
    if not args.confirm:
        print("=" * 72)
        print("完成（DRY-RUN，未写库）")
        return 0

    generated_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cover_src, generated_dir / cover_name)

    asset = catalog.create(
        project_id=f"upload-saltline-{os.urandom(4).hex()}",
        organization_id=ORG_ID,
        owner_user_id=OWNER_ID,
        kind="webpage",
        title=TITLE,
        preview_url="",
        prompt="",
        content=html_bytes.decode("utf-8", errors="replace"),
        cover_url=cover_url,
        cover_source="manual",
        cover_locked=True,
        summary=SUMMARY,
        summary_source="manual",
        summary_locked=True,
        title_source="manual",
        subject=SUBJECT,
        purpose=PURPOSE,
        origin="teacher_upload",
        origin_ref=SOURCE_FILENAME,
    )
    submitted = machine.submit(asset, actor_id=ACTOR_ID)
    approved = machine.approve(submitted, reviewed_version_id=asset.version_id, featured=True, actor_id=ACTOR_ID)
    print(f"        -> {approved.asset_id}  review={approved.review_state} featured={approved.featured}")
    print("=" * 72)
    print("完成（已写库）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
