"""S2 存量回填守卫测试（设计 5.3 B0–B5，验收 U5/U7/U8）。

针对真实库极端情况（creative_assets 50 件、html_versions/html_projects 均 0 行）：
- U5：回填后 50 件 work_state 全部 submitted，无空值。
- U7：review_state 分布与回填前一致（脚本不碰 review_state）。
- U8：html_versions/html_projects 行数保持 0（B3/B4 不造版本行）。
- 幂等：重复执行不再改写任何行。
- 防御：版本表非空时 B3 回填 reviewed_version_id、B4 回填 html_versions.review_state。
"""
from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

from scripts.backfill_creative_assets_tri_state import backfill, validate

# creative_assets 30 列（顺序与 catalog.py 建表 / _persist 一致）。
CREATIVE_ASSET_COLUMNS = (
    "asset_id", "project_id", "organization_id", "owner_user_id", "kind", "title",
    "preview_url", "prompt", "review_state", "featured", "cover_url", "process_steps",
    "grade_min", "grade_max", "visibility", "is_example", "lyrics", "duration_seconds",
    "content", "version_id", "deleted_at", "deleted_by", "deleted_reason", "origin",
    "origin_ref", "work_state", "submitted_at", "submitted_by", "reviewed_version_id", "review_note",
)


def _create_schema(connection: sqlite3.Connection) -> None:
    connection.execute(
        """create table if not exists creative_assets (
            asset_id text primary key, project_id text not null, organization_id text not null,
            owner_user_id text not null, kind text not null, title text not null, preview_url text not null,
            prompt text not null, review_state text not null, featured integer not null,
            cover_url text not null default '', process_steps text not null default '[]',
            grade_min integer not null default 3, grade_max integer not null default 6,
            visibility text not null default 'organization', is_example integer not null default 0,
            lyrics text not null default '', duration_seconds integer, content text not null default '',
            version_id text not null default '', deleted_at text not null default '', deleted_by text not null default '',
            deleted_reason text not null default '', origin text not null default 'student', origin_ref text not null default '',
            work_state text not null default 'draft', submitted_at text not null default '',
            submitted_by text not null default '', reviewed_version_id text not null default '', review_note text not null default ''
        )"""
    )
    connection.execute(
        "create table if not exists html_projects (project_id text primary key, owner_user_id text not null, current_version_id text, active_version_id text not null default '')"
    )
    connection.execute(
        """create table if not exists html_versions (
            version_id text primary key, project_id text not null, title text not null, html text not null,
            teaching_steps text not null, position integer not null, review_state text not null default '',
            created_at text not null default '', created_by text not null default '', submitted_at text not null default '',
            reviewed_at text not null default '', reviewed_by text not null default '', review_note text not null default '',
            version_number integer not null default 0, content_hash text not null default '')"""
    )


def _insert_asset(connection: sqlite3.Connection, asset_id: str, review_state: str) -> None:
    values = [
        asset_id, f"p-{asset_id}", "org-1", "student-1", "image", f"title-{asset_id}",
        "", "", review_state, 0, "", "[]", 3, 6, "organization", 0, "", None, "",
        "", "", "", "", "student", "", "draft", "", "", "", "",
    ]
    assert len(values) == len(CREATIVE_ASSET_COLUMNS), (len(values), len(CREATIVE_ASSET_COLUMNS))
    placeholders = ", ".join("?" for _ in CREATIVE_ASSET_COLUMNS)
    connection.execute(
        f"insert into creative_assets ({', '.join(CREATIVE_ASSET_COLUMNS)}) values ({placeholders})",
        values,
    )


def _seed_fifty(connection: sqlite3.Connection) -> dict[str, int]:
    # 20 approved / 15 pending / 15 rejected，匹配真实库无版本实体的极端情况。
    distribution = {"approved": 20, "pending": 15, "rejected": 15}
    index = 0
    for state, count in distribution.items():
        for _ in range(count):
            index += 1
            _insert_asset(connection, f"asset-{index:03d}", state)
    connection.commit()
    return distribution


def test_backfill_sets_all_work_state_submitted_u5() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "platform.db"
        connection = sqlite3.connect(path)
        _create_schema(connection)
        _seed_fifty(connection)
        before = validate(connection)
        assert before["creative_assets_total"] == 50
        assert before["work_state_draft"] == 50

        report = backfill(connection, batch_marker="test-batch")
        assert report["work_state_submitted"] == 50

        after = validate(connection)
        assert after["work_state_submitted"] == 50
        assert after["work_state_draft"] == 0
        assert after["work_state_empty"] == 0  # U5：无空值


def test_backfill_preserves_review_state_distribution_u7() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "platform.db"
        connection = sqlite3.connect(path)
        _create_schema(connection)
        expected = _seed_fifty(connection)
        before = validate(connection)

        backfill(connection)

        after = validate(connection)
        assert after["review_state_distribution"] == before["review_state_distribution"]
        assert after["review_state_distribution"] == expected


def test_backfill_does_not_create_version_rows_u8() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "platform.db"
        connection = sqlite3.connect(path)
        _create_schema(connection)
        _seed_fifty(connection)
        before = validate(connection)
        assert before["html_versions_rows"] == 0
        assert before["html_projects_rows"] == 0

        backfill(connection)

        after = validate(connection)
        assert after["html_versions_rows"] == 0  # U8：版本表行数不变（不造行）
        assert after["html_projects_rows"] == 0


def test_backfill_is_idempotent() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "platform.db"
        connection = sqlite3.connect(path)
        _create_schema(connection)
        _seed_fifty(connection)

        backfill(connection)
        report_second = backfill(connection)  # 重复执行不应再改写
        assert report_second["work_state_submitted"] == 0
        after = validate(connection)
        assert after["work_state_submitted"] == 50


def test_backfill_b3_b4_with_existing_version_rows() -> None:
    """防御：版本表非空时 B3 回填 reviewed_version_id、B4 回填 html_versions.review_state。"""
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "platform.db"
        connection = sqlite3.connect(path)
        _create_schema(connection)
        # 一个 approved 资产，引用一个真实存在的版本。
        _insert_asset(connection, "asset-approved", "approved")
        connection.execute(
            "update creative_assets set kind='webpage', version_id='ver-1' where asset_id='asset-approved'"
        )
        connection.execute(
            "insert into html_projects values ('proj-1', 'student-1', 'ver-1', '')"
        )
        connection.execute(
            "insert into html_versions (version_id, project_id, title, html, teaching_steps, position, review_state) "
            "values ('ver-1', 'proj-1', 't', '<html></html>', '[]', 0, '')"
        )
        connection.commit()

        backfill(connection)

        reviewed = connection.execute(
            "select reviewed_version_id from creative_assets where asset_id='asset-approved'"
        ).fetchone()[0]
        assert reviewed == "ver-1"  # B3 命中
        version_review_state = connection.execute(
            "select review_state from html_versions where version_id='ver-1'"
        ).fetchone()[0]
        assert version_review_state == "approved"  # B4 命中（被 approved 资产引用）
