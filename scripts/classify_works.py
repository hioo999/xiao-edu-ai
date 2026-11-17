"""作品分类回填：给既有 creative_assets 补「学科(subject) + 用途(purpose)」。

决策（2026-11-15）：半自动初分 + 老师确认。
* 初分用**标题关键词规则**，零 token 成本、可复现、可解释。这批作品标题都很
  明确（「数学大作战」「木兰诗」「3D通电螺线管」），规则足够；只有少数含糊的
  落到「综合 / 自由创作」由老师在管理端改。
* 默认 dry-run 只打印将要写的变更，一个字不写库；``--confirm`` 才写。
* 幂等：只填 subject/purpose 为空的作品；已有值的（老师改过的）一律不动。
* 只 UPDATE subject/purpose 两列，绝不碰其它列；跳过回收站作品。
* 不做模型调用：省 token、可离线跑、结果可复现。要 AI 版可另写脚本。

用法::

    # 预览（默认，安全）—— 用本地 dev 库
    PYTHONPATH=. uv run --project apps/api python scripts/classify_works.py \\
        --db var/platform.db

    # 预览生产库（只读拷贝或直接指向，dry-run 不写）
    PYTHONPATH=. uv run --project apps/api python scripts/classify_works.py \\
        --db /path/to/platform.db

    # 确认写库
    PYTHONPATH=. uv run --project apps/api python scripts/classify_works.py \\
        --db var/platform.db --confirm
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

# 与 catalog.py / api-client.ts 的词表一一对应。
SUBJECTS = ("语文", "数学", "英语", "科学", "综合")
PURPOSES = ("游戏互动", "知识学习", "绘本漫画", "科普探究", "故事剧场", "自由创作")

# 规则表：(词表值, 关键词元组)。按顺序匹配，命中即停；标题先转小写。
# 学科规则
SUBJECT_RULES = (
    ("数学", ("数学", "加减乘除", "算术", "数独", "乘法", "除法", "俄罗斯方块")),
    ("英语", ("英语", "english", "pride", "prejudice", "单词", "字母")),
    ("科学", ("螺线管", "磁场", "无人机", "等高线", "测绘", "太阳系", "AI识别", "通电", "温度", "极地", "玉兔", "登月", "航天", "火箭")),
    ("语文", ("语文", "木兰", "西游记", "世说新语", "古诗", "读音", "字词", "汉字", "场景歌", "小蝌蚪", "埙", "文学", "作文", "写话", "诗", "故事")),
)
# 用途规则
PURPOSE_RULES = (
    ("游戏互动", ("大作战", "游戏", "闯关", "闯", "保卫", "防御", "defense", "tank", "mario", "snake", "俄罗斯方块", "赛跑", "养成", "积分", "点魔法")),
    ("绘本漫画", ("绘本", "漫画", "小狐狸", "图书馆里", "场景歌")),
    ("科普探究", ("螺线管", "磁场", "无人机", "等高线", "测绘", "太阳系", "AI识别", "通电", "温度", "极地")),
    ("故事剧场", ("剧场", "剧本", "81难", "西游记", "木兰诗", "埙的故事", "飞天梦", "宣讲卡", "玉兔", "登月")),
    ("知识学习", ("数学", "语文", "英语", "读音", "字词", "汉字", "学习", "大闯关", "小管家", "观察")),
)
DEFAULT_SUBJECT = "综合"
DEFAULT_PURPOSE = "自由创作"


def classify(title: str) -> tuple[str, str]:
    text = (title or "").lower()
    subject = DEFAULT_SUBJECT
    for value, keywords in SUBJECT_RULES:
        if any(keyword.lower() in text for keyword in keywords):
            subject = value
            break
    purpose = DEFAULT_PURPOSE
    for value, keywords in PURPOSE_RULES:
        if any(keyword.lower() in text for keyword in keywords):
            purpose = value
            break
    return subject, purpose


def main() -> int:
    parser = argparse.ArgumentParser(description="作品学科/用途分类回填（默认 dry-run）")
    parser.add_argument("--db", required=True, help="platform.db 路径")
    parser.add_argument("--confirm", action="store_true", help="真正写库；不带则只预览")
    parser.add_argument("--all", action="store_true", help="连已有分类的作品也重新计算（默认只填空的）")
    args = parser.parse_args()

    db = Path(args.db)
    if not db.exists():
        print(f"数据库不存在：{db}", file=sys.stderr)
        return 2

    conn = sqlite3.connect(f"file:{db}?mode={'rw' if args.confirm else 'ro'}", uri=True)
    conn.row_factory = sqlite3.Row
    cols = {row[1] for row in conn.execute("pragma table_info(creative_assets)")}
    if "subject" not in cols or "purpose" not in cols:
        print("库里还没有 subject/purpose 列：请先部署新版本 api（启动时自动加列）再跑本脚本。", file=sys.stderr)
        return 2

    where = "deleted_at = ''" if not args.all else "1=1"
    if not args.all:
        where += " and (subject is null or subject = '') and (purpose is null or purpose = '')"
    rows = conn.execute(f"select asset_id, title, subject, purpose from creative_assets where {where} order by title").fetchall()

    print(f"{'标题':<44} {'学科':<6} {'用途':<8} 现状态")
    print("-" * 72)
    changes = []
    for row in rows:
        subject, purpose = classify(row["title"])
        current = "待填" if not row["subject"] and not row["purpose"] else f"{row['subject'] or '-'}/{row['purpose'] or '-'}"
        print(f"{row['title'][:42]:<44} {subject:<6} {purpose:<8} {current}")
        changes.append((subject, purpose, row["asset_id"]))

    print("-" * 72)
    print(f"共 {len(changes)} 件待分类。")
    if not args.confirm:
        print("DRY-RUN：未写库。确认无误后加 --confirm 执行。")
        return 0

    with conn:
        conn.executemany("update creative_assets set subject = ?, purpose = ? where asset_id = ?", changes)
    print(f"已写库 {len(changes)} 件。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
