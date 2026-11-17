"""8 个富化字段的存取、默认值与跨进程指纹。

线上已有的 58 行存量作品在 ALTER 之后必须拿到 ``title_source='legacy'``，
而新作品必须是 ``'manual'``——两者混掉的后果是批量提纯会把老师新填的标题
也一起改掉。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from apps.api.app.projects.catalog import CreativeAsset, CreativeAssetCatalog

NEW_FIELDS = (
    "summary",
    "summary_source",
    "cover_source",
    "cover_prompt",
    "cover_locked",
    "summary_locked",
    "title_source",
    "cover_error",
)


def _create(catalog: CreativeAssetCatalog, **overrides):
    kwargs = dict(
        project_id="p-1", organization_id="org-001", owner_user_id="student-001",
        kind="webpage", title="太阳系小网站", preview_url="", prompt="做一个太阳系网页",
    )
    kwargs.update(overrides)
    return catalog.create(**kwargs)


def test_new_fields_survive_a_sqlite_roundtrip(tmp_path: Path) -> None:
    catalog = CreativeAssetCatalog(tmp_path / "platform.db")
    asset = _create(
        catalog,
        summary="孩子们做的一个能拖动星球的小网页。",
        summary_source="ai",
        cover_source="ai",
        cover_prompt="儿童友好的扁平插画风格",
        cover_locked=True,
        summary_locked=True,
        title_source="filename_clean",
        cover_error="",
    )

    reopened = CreativeAssetCatalog(tmp_path / "platform.db").get(asset.asset_id, "org-001")

    assert reopened.summary == "孩子们做的一个能拖动星球的小网页。"
    assert reopened.summary_source == "ai"
    assert reopened.cover_source == "ai"
    assert reopened.cover_prompt == "儿童友好的扁平插画风格"
    assert reopened.cover_locked is True
    assert reopened.summary_locked is True
    assert reopened.title_source == "filename_clean"
    assert reopened.cover_error == ""


def test_apply_enrichment_writes_only_enrichment_fields(tmp_path: Path) -> None:
    catalog = CreativeAssetCatalog(tmp_path / "platform.db")
    asset = _create(catalog)
    catalog._review(asset.asset_id, "org-001", "approved", True)

    updated = catalog.apply_enrichment(
        asset.asset_id, "org-001",
        cover_url="/generated-assets/cover-abc.webp", cover_source="ai", cover_error="",
    )

    assert updated.cover_url == "/generated-assets/cover-abc.webp"
    assert updated.cover_source == "ai"
    # 审核态 / 创作态 / 可见性不受富化影响
    assert updated.review_state == "approved"
    assert updated.work_state == "submitted"
    assert updated.visibility == "organization"
    assert updated.featured is True


def test_apply_enrichment_rejects_unknown_fields(tmp_path: Path) -> None:
    catalog = CreativeAssetCatalog(tmp_path / "platform.db")
    asset = _create(catalog)

    try:
        catalog.apply_enrichment(asset.asset_id, "org-001", review_state="approved")
    except ValueError as exc:
        assert "review_state" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("apply_enrichment 必须拒绝富化以外的字段")


def test_dataclass_defaults_match_the_column_defaults() -> None:
    asset = CreativeAsset("a", "p", "org", "u", "webpage", "标题", "", "")
    assert asset.summary == ""
    assert asset.summary_source == ""
    assert asset.cover_source == "none"
    assert asset.cover_prompt == ""
    assert asset.cover_locked is False
    assert asset.summary_locked is False
    # 列默认是 legacy（给 ALTER 后的存量行用），create() 形参默认才是 manual
    assert asset.title_source == "legacy"
    assert asset.cover_error == ""


def test_create_defaults_title_source_to_manual(tmp_path: Path) -> None:
    catalog = CreativeAssetCatalog(tmp_path / "platform.db")
    assert _create(catalog).title_source == "manual"


def test_legacy_rows_get_legacy_title_source_after_migration(tmp_path: Path) -> None:
    """模拟线上存量库：先按旧结构建表写一行，再让 catalog 自愈补列。"""
    path = tmp_path / "platform.db"
    with sqlite3.connect(path) as connection:
        connection.execute("""create table creative_assets (
            asset_id text primary key, project_id text not null, organization_id text not null,
            owner_user_id text not null, kind text not null, title text not null, preview_url text not null,
            prompt text not null, review_state text not null, featured integer not null,
            cover_url text not null default '', process_steps text not null default '[]',
            grade_min integer not null default 3, grade_max integer not null default 6,
            visibility text not null default 'organization', is_example integer not null default 0,
            lyrics text not null default '', duration_seconds integer, content text not null default '',
            version_id text not null default '',
            deleted_at text not null default '', deleted_by text not null default '',
            deleted_reason text not null default '',
            origin text not null default 'student', origin_ref text not null default '',
            work_state text not null default 'draft', submitted_at text not null default '',
            submitted_by text not null default '', reviewed_version_id text not null default '',
            review_note text not null default ''
        )""")
        connection.execute(
            "insert into creative_assets (asset_id, project_id, organization_id, owner_user_id, kind, title, preview_url, prompt, review_state, featured) values ('asset-old', 'p', 'org-001', 'u', 'webpage', '老作品', '', '老提示词', 'approved', 0)"
        )

    catalog = CreativeAssetCatalog(path)
    legacy = catalog.get("asset-old", "org-001")

    assert legacy.title_source == "legacy"
    assert legacy.cover_source == "none"
    assert legacy.cover_locked is False and legacy.summary_locked is False
    assert legacy.summary == "" and legacy.cover_error == ""


def test_fingerprint_detects_a_remote_cover_write(tmp_path: Path) -> None:
    """**P0 回归**：worker 进程改了 cover_url，API 进程必须重载。"""
    path = tmp_path / "platform.db"
    api_catalog = CreativeAssetCatalog(path)   # 模拟常驻的 API 进程
    worker_catalog = CreativeAssetCatalog(path)  # 模拟独立 worker 进程
    asset = _create(worker_catalog)
    api_catalog.list_showcase("org-001")  # 消耗掉首次同步

    worker_catalog.apply_enrichment(
        asset.asset_id, "org-001",
        cover_url="/generated-assets/cover-worker.webp", cover_source="ai",
    )

    assert api_catalog.get(asset.asset_id, "org-001").cover_url == "/generated-assets/cover-worker.webp"
    assert api_catalog.get(asset.asset_id, "org-001").cover_source == "ai"


def test_fingerprint_detects_remote_summary_and_cover_error_changes(tmp_path: Path) -> None:
    path = tmp_path / "platform.db"
    api_catalog = CreativeAssetCatalog(path)
    worker_catalog = CreativeAssetCatalog(path)
    asset = _create(worker_catalog)
    api_catalog.list_showcase("org-001")

    worker_catalog.apply_enrichment(asset.asset_id, "org-001", summary="新写的简介", summary_source="ai")
    assert api_catalog.get(asset.asset_id, "org-001").summary == "新写的简介"

    worker_catalog.apply_enrichment(asset.asset_id, "org-001", cover_error="供应商超时")
    assert api_catalog.get(asset.asset_id, "org-001").cover_error == "供应商超时"

    worker_catalog.apply_enrichment(asset.asset_id, "org-001", cover_locked=True)
    assert api_catalog.get(asset.asset_id, "org-001").cover_locked is True


def test_fingerprint_select_lists_every_enrichment_column(tmp_path: Path) -> None:
    """指纹漏字段是最隐蔽的一类 bug，直接断言 select 列表本身。"""
    catalog = CreativeAssetCatalog(tmp_path / "platform.db")
    _create(catalog)
    row = catalog._read_fingerprint()[0]

    # asset_id … origin, length(content), cover_url, summary, cover_source,
    # cover_error, title_source, cover_locked, summary_locked, subject, purpose
    assert len(row) == 20
    assert row[-9] == ""            # cover_url
    assert row[-8] == ""            # summary
    assert row[-7] == "none"        # cover_source
    assert row[-6] == ""            # cover_error
    assert row[-5] == "manual"      # title_source
    assert row[-4] == 0             # cover_locked
    assert row[-3] == 0             # summary_locked
    assert row[-2] == ""            # subject
    assert row[-1] == ""            # purpose
