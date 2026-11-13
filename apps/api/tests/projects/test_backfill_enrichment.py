"""存量回填脚本 `scripts/backfill_work_enrichment.py` 的行为契约。

覆盖点（对应设计 T16 的验收项）：
- dry-run 一个字都不写库；
- 幂等：连跑两次，第二次 0 变更；
- 锁定件 / 回收站件被跳过；
- `--asset-ids-file` 只处理指定件；
- 标题 UPDATE 后 `title_source` 正确（filename_clean / fallback）；
- 模板简介写入后 `summary_source == "template"`；
- 封面只入队、绝不调供应商（不产生 generated-assets 文件、不写 cover_url）。
"""

from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.enrichment.jobs import EnrichmentJobStore
from scripts.backfill_work_enrichment import (
    SUMMARY_SOURCE_TEMPLATE,
    apply_backfill,
    main,
    plan_backfill,
)

# parents: [0]=tests/projects [1]=tests [2]=apps/api [3]=apps [4]=仓库根
REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPT_PATH = REPO_ROOT / "scripts" / "backfill_work_enrichment.py"
ORGANIZATION_ID = "org-backfill"

#: 回填只允许改这四列，其余列必须逐字节不变。
MUTABLE_COLUMNS = {"title", "title_source", "summary", "summary_source"}


def _connect(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection


def _dump_rows(db_path: Path) -> list[dict[str, object]]:
    """整表快照，用于「一个字都不许改」的全等比较。"""
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in connection.execute("select * from creative_assets order by asset_id")]
    finally:
        connection.close()


def _row(db_path: Path, asset_id: str) -> dict[str, object]:
    connection = _connect(db_path)
    try:
        found = connection.execute("select * from creative_assets where asset_id = ?", (asset_id,)).fetchone()
        assert found is not None, asset_id
        return dict(found)
    finally:
        connection.close()


def _jobs(db_path: Path, kind: str | None = None) -> list[dict[str, object]]:
    connection = _connect(db_path)
    try:
        try:
            if kind is None:
                rows = connection.execute("select * from asset_enrichment_jobs").fetchall()
            else:
                rows = connection.execute("select * from asset_enrichment_jobs where kind = ?", (kind,)).fetchall()
        except sqlite3.OperationalError:  # 还没建表 == 一条没排过
            return []
        return [dict(row) for row in rows]
    finally:
        connection.close()


@pytest.fixture()
def seeded_db(tmp_path: Path) -> Path:
    """一个含 6 件典型作品的临时库：待改、手动、已锁、已齐、回收站各一类。"""
    db_path = tmp_path / "platform.db"
    catalog = CreativeAssetCatalog(str(db_path))

    def make(title: str, *, kind: str = "webpage", title_source: str = "legacy", **extra: object) -> str:
        asset = catalog.create(
            project_id="project-backfill",
            organization_id=ORGANIZATION_ID,
            owner_user_id="student-001",
            kind=kind,
            title=title,
            preview_url="",
            prompt="原始创作想法，回填脚本不许动它",
            title_source=title_source,
            **extra,
        )
        return asset.asset_id

    # 1) 版本号 / 扩展名残留：待规范化 + 缺简介 + 缺封面。
    filename_title = make("太阳系小网站_v2_final(1).html")
    # 2) 纯机器名：规范化只能走 fallback。
    fallback_title = make("index")
    # 3) 相机默认文件名：清洗后是「IMG 1430」，必须落到兜底而不是半机器标题。
    camera_title = make("IMG_20241106_1430.jpg")
    # 4) 老师手工命名：标题不许改，但简介/封面照常补。
    manual_title = make("第二版", title_source="manual")
    # 5) 全部锁定：一件都不能碰。
    locked = make(
        "锁定作品",
        cover_source="manual",
        cover_locked=True,
        summary_locked=True,
        summary="老师手写的简介",
        cover_url="/works/locked/media/cover",
    )
    # 6) 信息已齐：直接跳过。
    filled = make(
        "海底世界探秘",
        title_source="manual",
        summary="已经有的简介",
        summary_source="manual",
        cover_url="/works/filled/media/cover",
        cover_source="ai",
    )
    # 7) 回收站：连计数都要单独列出来，绝不处理。
    trashed = make("已删除的作品")
    connection = sqlite3.connect(db_path)
    connection.execute(
        "update creative_assets set deleted_at = ? where asset_id = ?",
        ("2026-11-01T00:00:00+00:00", trashed),
    )
    connection.commit()
    connection.close()

    return db_path


def test_dry_run_writes_nothing(seeded_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = _dump_rows(seeded_db)

    exit_code = main(["--db", str(seeded_db)])
    output = capsys.readouterr().out

    assert exit_code == 0
    assert "dry-run" in output
    assert "封面待入队" in output
    assert _dump_rows(seeded_db) == before, "dry-run 不允许改任何一行"
    assert _jobs(seeded_db) == [], "dry-run 不允许入队"


def test_plan_is_pure_and_reports_counts(seeded_db: Path) -> None:
    connection = _connect(seeded_db)
    try:
        plan = plan_backfill(connection)
    finally:
        connection.close()

    # 7 件里回收站那件不参与，剩 6 件候选。
    assert plan.scanned == 6
    assert plan.trashed_skipped == 1
    # 锁定件与已齐件都算「跳过」，但要能区分原因。
    assert len(plan.locked_skipped) == 1
    assert len(plan.filled_skipped) == 1
    # 标题：版本号残留、纯机器名、相机文件名三件要改。
    assert len(plan.title_changes) == 3
    # 简介：四件空简介（1、2、3、4）都要补模板句。
    assert len(plan.summary_writes) == 4
    # 封面：四件没封面的都入队。
    assert len(plan.cover_enqueues) == 4
    assert plan.summary_line().startswith("扫描 6 件")


def test_title_update_sets_expected_title_source(seeded_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--db", str(seeded_db), "--confirm"]) == 0
    capsys.readouterr()

    rows = _dump_rows(seeded_db)
    connection = _connect(seeded_db)
    try:
        by_title = {
            str(row["title"]): dict(row)
            for row in connection.execute("select * from creative_assets").fetchall()
        }
    finally:
        connection.close()

    # filename_clean：去掉版本号 / 扩展名，保留可读中文。
    assert "太阳系小网站" in by_title
    assert by_title["太阳系小网站"]["title_source"] == "filename_clean"

    # fallback：机器名（index / 相机文件名）提不出关键词，走「未命名类型词」兜底。
    # 2026-11 起兜底命名不再带随机序号（「作品 87」对家长零信息量），所以判的是
    # 「未命名」前缀而不是「作品」前缀。
    fallback_titles = [title for title in by_title if title.startswith("未命名")]
    assert len(fallback_titles) >= 1, by_title.keys()
    for title in fallback_titles:
        assert by_title[title]["title_source"] == "fallback"
        assert not any(character.isdigit() for character in title), title
    # 相机文件名不许把「IMG 1430」这种半机器标题留在展厅里
    assert not any("IMG" in title.upper() for title in by_title)

    # 手工命名的标题一个字都没动。
    assert any(row["title"] == "第二版" and row["title_source"] == "manual" for row in rows)


def test_template_summary_is_written_with_template_source(seeded_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--db", str(seeded_db), "--confirm"]) == 0
    capsys.readouterr()

    connection = _connect(seeded_db)
    try:
        filled = [
            dict(row)
            for row in connection.execute(
                "select * from creative_assets where summary_source = ?", (SUMMARY_SOURCE_TEMPLATE,)
            ).fetchall()
        ]
    finally:
        connection.close()

    assert len(filled) == 4, "四件空简介都应写入模板句"
    for row in filled:
        assert str(row["summary"]).startswith("这是一件"), row["summary"]
        assert row["summary_source"] == SUMMARY_SOURCE_TEMPLATE
        # 简介写完不等于锁定：AI 之后仍然可以升级它。
        assert row["summary_locked"] == 0


def test_cover_is_only_enqueued_never_generated(
    seeded_db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    generated = tmp_path / "generated-assets"
    generated.mkdir()
    monkeypatch.setenv("GENERATED_ASSET_STORAGE_PATH", str(generated))

    assert main(["--db", str(seeded_db), "--confirm"]) == 0
    capsys.readouterr()

    cover_jobs = _jobs(seeded_db, "cover")
    assert len(cover_jobs) == 4
    assert all(job["state"] == "queued" for job in cover_jobs)

    # 封面字段一个都没写，文件目录也必须是空的：脚本不生成任何图片。
    connection = _connect(seeded_db)
    try:
        backfilled = [
            dict(row)
            for row in connection.execute(
                "select * from creative_assets where asset_id in (?, ?)",
                tuple(job["asset_id"] for job in cover_jobs)[:2],
            ).fetchall()
        ]
    finally:
        connection.close()
    for row in backfilled:
        assert str(row["cover_url"]) == ""
        assert str(row["cover_source"]) == "none"
        assert str(row["cover_error"]) == ""
    assert list(generated.iterdir()) == []

    # 结构性保证：脚本连供应商/生成器的导入都没有，不可能偷偷生图。
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    assert "generate_cover_image" not in source
    assert "EnrichmentService" not in source


def test_second_run_is_a_noop(seeded_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--db", str(seeded_db), "--confirm"]) == 0
    capsys.readouterr()
    after_first = _dump_rows(seeded_db)
    jobs_after_first = _jobs(seeded_db)

    assert main(["--db", str(seeded_db), "--confirm"]) == 0
    second_output = capsys.readouterr().out

    assert "标题待改 0" in second_output
    assert "简介待补 0" in second_output
    assert "封面待入队 0" in second_output
    assert "[已执行] {'titles_updated': 0, 'summaries_written': 0, 'jobs_queued': 0, 'jobs_deduplicated': 0}" in second_output
    assert _dump_rows(seeded_db) == after_first, "第二次运行不允许再改任何一行"
    assert _jobs(seeded_db) == jobs_after_first, "第二次运行不允许再入队"


def test_locked_and_trashed_assets_are_untouched(seeded_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    connection = _connect(seeded_db)
    try:
        before = {
            str(row["asset_id"]): dict(row)
            for row in connection.execute("select * from creative_assets").fetchall()
        }
    finally:
        connection.close()

    assert main(["--db", str(seeded_db), "--confirm"]) == 0
    capsys.readouterr()

    connection = _connect(seeded_db)
    try:
        after = {
            str(row["asset_id"]): dict(row)
            for row in connection.execute("select * from creative_assets").fetchall()
        }
    finally:
        connection.close()

    locked_ids = [asset_id for asset_id, row in after.items() if row["cover_locked"] and row["summary_locked"]]
    trashed_ids = [asset_id for asset_id, row in after.items() if row["deleted_at"]]
    assert len(locked_ids) == 1 and len(trashed_ids) == 1
    for asset_id in [*locked_ids, *trashed_ids]:
        assert after[asset_id] == before[asset_id], "锁定件与回收站件必须逐列不变"
        assert not [job for job in _jobs(seeded_db) if job["asset_id"] == asset_id]

    # 已齐件也不该被动：标题/简介/封面都保持原值。
    filled = next(row for row in after.values() if row["title"] == "海底世界探秘")
    assert filled["summary"] == "已经有的简介"
    assert filled["cover_url"] == "/works/filled/media/cover"


def test_asset_ids_file_limits_scope(seeded_db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    connection = _connect(seeded_db)
    try:
        target = connection.execute(
            "select asset_id from creative_assets where title = ?", ("index",)
        ).fetchone()["asset_id"]
    finally:
        connection.close()
    ids_file = tmp_path / "ids.txt"
    ids_file.write_text(f"{target}\n", encoding="utf-8")

    assert main(["--db", str(seeded_db), "--asset-ids-file", str(ids_file)]) == 0
    output = capsys.readouterr().out
    assert "扫描 1 件" in output

    assert main(["--db", str(seeded_db), "--asset-ids-file", str(ids_file), "--confirm"]) == 0
    capsys.readouterr()

    connection = _connect(seeded_db)
    try:
        # 只统计脚本写出的模板句：夹具里本来就带简介的两件（锁定件 / 已齐件）不算。
        changed = [
            str(row["asset_id"])
            for row in connection.execute(
                "select asset_id from creative_assets where summary_source = ?", (SUMMARY_SOURCE_TEMPLATE,)
            ).fetchall()
        ]
        touched_titles = [
            str(row["asset_id"])
            for row in connection.execute(
                "select asset_id from creative_assets where title_source in ('filename_clean', 'fallback')"
            ).fetchall()
        ]
    finally:
        connection.close()
    assert changed == [target], "只有清单内的作品被回填"
    assert touched_titles == [target], "清单外作品的标题不许被规范化"


def test_limit_caps_how_many_assets_are_processed(seeded_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--db", str(seeded_db), "--limit", "1", "--confirm"]) == 0
    capsys.readouterr()

    connection = _connect(seeded_db)
    try:
        written = connection.execute(
            "select count(*) as total from creative_assets where summary_source = ?", (SUMMARY_SOURCE_TEMPLATE,)
        ).fetchone()["total"]
    finally:
        connection.close()
    assert written == 1


def test_only_mutable_columns_change(seeded_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    connection = _connect(seeded_db)
    try:
        before = {
            str(row["asset_id"]): dict(row)
            for row in connection.execute("select * from creative_assets").fetchall()
        }
    finally:
        connection.close()

    assert main(["--db", str(seeded_db), "--confirm"]) == 0
    capsys.readouterr()

    connection = _connect(seeded_db)
    try:
        after = {
            str(row["asset_id"]): dict(row)
            for row in connection.execute("select * from creative_assets").fetchall()
        }
    finally:
        connection.close()

    assert before.keys() == after.keys(), "不允许新增或删除作品行"
    for asset_id, after_row in after.items():
        for column, value in after_row.items():
            if column in MUTABLE_COLUMNS:
                continue
            assert value == before[asset_id][column], f"{asset_id}.{column} 被回填脚本改动了"


def test_no_ai_summary_flag_keeps_queue_quiet(seeded_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--db", str(seeded_db), "--confirm", "--no-ai-summary"]) == 0
    capsys.readouterr()

    assert _jobs(seeded_db, "summary") == []
    assert len(_jobs(seeded_db, "cover")) == 4
    # 模板句照旧写进去，展厅不会因此空着。
    connection = _connect(seeded_db)
    try:
        total = connection.execute(
            "select count(*) as total from creative_assets where summary_source = ?", (SUMMARY_SOURCE_TEMPLATE,)
        ).fetchone()["total"]
    finally:
        connection.close()
    assert total == 4


def test_apply_backfill_is_idempotent_at_function_level(seeded_db: Path) -> None:
    """绕过 CLI 直接跑两遍 core 函数，结果同样必须是 no-op。"""
    connection = _connect(seeded_db)
    try:
        first = apply_backfill(connection, plan_backfill(connection), jobs=EnrichmentJobStore(str(seeded_db)))
        second = apply_backfill(connection, plan_backfill(connection), jobs=EnrichmentJobStore(str(seeded_db)))
    finally:
        connection.close()

    assert first["titles_updated"] == 3
    assert first["summaries_written"] == 4
    assert first["jobs_queued"] == 8  # 4 张封面 + 4 条 AI 简介
    assert second == {
        "titles_updated": 0,
        "summaries_written": 0,
        "jobs_queued": 0,
        "jobs_deduplicated": 0,
    }


def test_legacy_titles_with_version_noise_are_normalized(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """P1 回归点：``03_水的循环-最终版.pptx`` / ``太阳系小网站_v2_final(1).html``。

    这类标题中文、无机器名标记、长度合法，``looks_like_filename`` 判不出来；
    如果挑件只看它，存量回填的「标题待改」会是 0 —— 用户最想解决的诉求完全没生效。
    """
    db_path = tmp_path / "platform.db"
    catalog = CreativeAssetCatalog(str(db_path))
    for title, kind in (("03_水的循环-最终版.pptx", "document"), ("太阳系小网站_v2_final(1).html", "webpage")):
        catalog.create(
            project_id="project-legacy", organization_id=ORGANIZATION_ID, owner_user_id="student-001",
            kind=kind, title=title, preview_url="", prompt="", title_source="legacy",
        )

    assert main(["--db", str(db_path)]) == 0
    output = capsys.readouterr().out

    assert "扫描 2 件" in output
    assert "标题待改 2" in output
    assert "「03_水的循环-最终版.pptx」→「水的循环」" in output
    assert "「太阳系小网站_v2_final(1).html」→「太阳系小网站」" in output
    # dry-run 不改库
    connection = _connect(db_path)
    try:
        titles = {str(row["title"]) for row in connection.execute("select title from creative_assets").fetchall()}
    finally:
        connection.close()
    assert titles == {"03_水的循环-最终版.pptx", "太阳系小网站_v2_final(1).html"}

    assert main(["--db", str(db_path), "--confirm"]) == 0
    capsys.readouterr()
    connection = _connect(db_path)
    try:
        after = {
            str(row["title"]): str(row["title_source"])
            for row in connection.execute("select title, title_source from creative_assets").fetchall()
        }
    finally:
        connection.close()
    assert after == {"水的循环": "filename_clean", "太阳系小网站": "filename_clean"}


def test_creation_prompts_stored_as_titles_are_replaced(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """线上 58 件里有 4 件把「发给助手的一句需求」存成了标题。

    ``做一个海底世界网页`` 这类既是中文、又没有机器名标记、清洗也不会掉字，
    只按「是文件名」或「清洗有变化」挑件会一件都挑不出来，回填等于没跑。
    ``AI 对话：…`` 前缀会先被剥掉，引号里的「我的妈妈」是真主题，要留住。
    """
    db_path = tmp_path / "platform.db"
    catalog = CreativeAssetCatalog(str(db_path))
    cases = (
        ("做一个海底世界网页", "webpage"),
        ("AI 对话：帮我写一篇主题“我的妈妈”作文", "text"),
        ("继续完成。", "webpage"),
        ("点击麽法收会弹出不一样的效果。。。", "webpage"),
    )
    for title, kind in cases:
        catalog.create(
            project_id="project-prompt", organization_id=ORGANIZATION_ID, owner_user_id="student-001",
            kind=kind, title=title, preview_url="", prompt="", title_source="legacy",
        )

    assert main(["--db", str(db_path)]) == 0
    output = capsys.readouterr().out

    assert "扫描 4 件" in output
    assert "标题待改 4" in output
    # 需求原句不能留在展厅里；带引号主题的那件保住「我的妈妈」
    # （标题串里没有扩展名，类型词推不出具体品类，落「作品 · 我的妈妈」，后续由 AI 标题细化）
    assert "「做一个海底世界网页」→「未命名作品」" in output
    assert "「AI 对话：帮我写一篇主题“我的妈妈”作文」→「作品 · 我的妈妈」" in output

    assert main(["--db", str(db_path), "--confirm"]) == 0
    capsys.readouterr()
    connection = _connect(db_path)
    try:
        after = [
            dict(row)
            for row in connection.execute("select title, title_source from creative_assets").fetchall()
        ]
    finally:
        connection.close()
    assert sorted(row["title"] for row in after) == ["作品 · 我的妈妈", "未命名作品", "未命名作品", "未命名作品"]
    assert {row["title_source"] for row in after} == {"fallback"}
    # 幂等：再跑一遍一件都不改
    assert main(["--db", str(db_path), "--confirm"]) == 0
    assert "标题待改 0" in capsys.readouterr().out
