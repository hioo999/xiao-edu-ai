"""Column alignment guards for the PostgreSQL storage classes.

SQLite is the only backend the other tests touch, so a mismatch between the
CREATE TABLE columns, the SELECT list and the INSERT placeholders would only
explode in production. A tiny psycopg stub lets us assert the three lists stay
in lockstep with the dataclasses.
"""

import sys
from dataclasses import fields

from apps.api.app.projects.catalog import CreativeAsset, PostgresCreativeAssetCatalog
from apps.api.app.projects.enrichment.jobs import PostgresEnrichmentJobStore
from apps.api.app.sharing.links import PostgresShareLinkService


def _statement(sql: str) -> str:
    return " ".join(str(sql).split())


def _table_of(statement: str, keyword: str) -> str:
    tokens = statement.split()
    return tokens[tokens.index(keyword) + 1].strip("(")


def _insert_columns(statement: str) -> list[str]:
    start = statement.index("(")
    end = statement.index(")", start)
    return [column.strip() for column in statement[start + 1:end].split(",") if column.strip()]


def _select_columns(statement: str) -> list[str]:
    lowered = statement.lower()
    return [column.strip() for column in statement[len("select "):lowered.index(" from ")].split(",") if column.strip()]


class _Cursor:
    def __init__(self, database: "_FakePsycopg") -> None:
        self._database = database
        self._rows: list[tuple] = []

    def execute(self, sql, params=()) -> None:
        statement = _statement(sql)
        self._database.queries.append((statement, tuple(params)))
        self._rows = list(self._database.select_rows.get(_table_of(statement, "from"), [])) if statement.lower().startswith("select") else []

    def fetchall(self) -> list[tuple]:
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def __enter__(self) -> "_Cursor":
        return self

    def __exit__(self, *exc_info) -> bool:
        return False


class _Connection:
    def __init__(self, database: "_FakePsycopg") -> None:
        self._database = database

    def cursor(self) -> _Cursor:
        return _Cursor(self._database)

    def __enter__(self) -> "_Connection":
        return self

    def __exit__(self, *exc_info) -> bool:
        return False


class _FakePsycopg:
    def __init__(self) -> None:
        self.queries: list[tuple[str, tuple]] = []
        self.select_rows: dict[str, list[tuple]] = {}

    def connect(self, _url: str) -> _Connection:
        return _Connection(self)

    def statements(self, prefix: str) -> list[tuple[str, tuple]]:
        return [(statement, params) for statement, params in self.queries if statement.lower().startswith(prefix)]


def test_postgres_asset_catalog_keeps_create_select_and_insert_aligned(monkeypatch) -> None:
    database = _FakePsycopg()
    monkeypatch.setitem(sys.modules, "psycopg", database)
    catalog = PostgresCreativeAssetCatalog("postgresql://stub/db")
    expected = len(fields(CreativeAsset))
    database.select_rows["runtime_creative_assets"] = [(
        "asset-1", "project-1", "org-001", "student-001", "webpage", "同一个标题", "/preview.png", "做个网页",
        "approved", True, "/cover.png", ["选定主题"], 3, 6, "organization", False, "小小歌词", 12, "正文", "project-001-v2",
        "", "", "", "teacher_upload", "太阳系小网站.html",
        "submitted", "2026-01-02T00:00:00+00:00", "student-001", "project-001-v2", "looks good",
        "会转的太阳系", "ai", "ai", "扁平插画，留白充足", True, False, "filename_clean", "",
        "科学", "科普探究",
    )]

    asset = catalog.get("asset-1", "org-001")
    reviewed = catalog._review("asset-1", "org-001", "approved", True)

    create_statement = database.statements("create")[0][0]
    select_statement = database.statements("select")[0][0]
    insert_statement, insert_params = database.statements("insert")[0]

    assert expected == 40
    for field in fields(CreativeAsset):
        assert field.name in create_statement
    assert len(_select_columns(select_statement)) == expected
    assert _select_columns(select_statement)[-15:] == [
        "work_state", "submitted_at", "submitted_by", "reviewed_version_id", "review_note",
        "summary", "summary_source", "cover_source", "cover_prompt", "cover_locked",
        "summary_locked", "title_source", "cover_error", "subject", "purpose",
    ]
    assert _insert_columns(insert_statement)[-2:] == ["subject", "purpose"]
    assert _insert_columns(insert_statement) == _select_columns(select_statement)
    assert insert_statement.count("%s") == len(insert_params) == expected
    # The positional row mapping must not shift when columns are appended.
    assert asset.version_id == "project-001-v2"
    assert asset.content == "正文"
    assert asset.duration_seconds == 12
    assert asset.lyrics == "小小歌词"
    assert asset.process_steps == ("选定主题",)
    assert asset.featured is True
    assert asset.deleted_at == "" and asset.is_deleted is False
    # ``origin`` is the provenance dimension and must survive the row mapping on
    # its own, independently of the ``is_example`` display flag.
    assert asset.origin == "teacher_upload" and asset.origin_ref == "太阳系小网站.html"
    assert asset.is_example is False
    # The tri-state columns (work_state / submitted_at / submitted_by /
    # reviewed_version_id / review_note) round-trip through the positional
    # mapping without disturbing the original 25-column layout.
    assert asset.work_state == "submitted"
    assert asset.submitted_at == "2026-01-02T00:00:00+00:00"
    assert asset.submitted_by == "student-001"
    assert asset.reviewed_version_id == "project-001-v2"
    assert asset.review_note == "looks good"
    assert reviewed.version_id == "project-001-v2"
    assert reviewed.origin == "teacher_upload"
    assert reviewed.work_state == "submitted"
    assert insert_params[19] == "project-001-v2"
    assert tuple(insert_params[-5:]) != ()
    assert tuple(insert_params[-15:-10]) == ("submitted", "2026-01-02T00:00:00+00:00", "student-001", "project-001-v2", "looks good")
    # 富化字段必须在 SELECT 与 INSERT 的尾部同步出现，单独校验一遍，
    # 否则第 31 列之后的错位只有线上才会暴露。尾部最后两列是 subject/purpose。
    assert tuple(insert_params[-10:-2]) == (
        "会转的太阳系", "ai", "ai", "扁平插画，留白充足", True, False, "filename_clean", "",
    )
    assert tuple(insert_params[-2:]) == ("科学", "科普探究")
    assert asset.summary == "会转的太阳系"
    assert asset.summary_source == "ai"
    assert asset.cover_source == "ai"
    assert asset.cover_prompt == "扁平插画，留白充足"
    assert asset.cover_locked is True
    assert asset.summary_locked is False
    assert asset.title_source == "filename_clean"
    assert asset.cover_error == ""
    # _review 只改审核态，富化字段必须原样带过去，不能被默认值冲掉。
    assert reviewed.summary == "会转的太阳系" and reviewed.cover_source == "ai"


def test_postgres_share_links_keep_create_select_and_insert_aligned(monkeypatch) -> None:
    database = _FakePsycopg()
    monkeypatch.setitem(sys.modules, "psycopg", database)
    links = PostgresShareLinkService("postgresql://stub/db")
    database.select_rows["runtime_share_links"] = [("token-1", "asset-1", None, True, False, "org-001", "student-001", "2026-01-01T00:00:00+00:00")]

    created = links.create("asset-1", expires_at=None, allow_download=False, organization_id="org-001", owner_user_id="student-001")
    stored = links.get("token-1")

    create_statement = database.statements("create")[0][0]
    select_statement = database.statements("select")[0][0]
    insert_statement, insert_params = database.statements("insert")[0]

    assert "created_at" in create_statement
    assert len(_select_columns(select_statement)) == 8
    assert _insert_columns(insert_statement) == _select_columns(select_statement)
    assert insert_statement.count("%s") == len(insert_params) == 8
    assert insert_params[-1] == created.created_at != ""
    assert stored.created_at == "2026-01-01T00:00:00+00:00"
    assert [link.token for link in links.list_active_for_project("asset-1", "org-001")] == ["token-1"]


# ---------------------------------------------------------------------------
# 富化任务账本（PostgreSQL 版）
#
# 这张表的「建表 11 列 / SELECT 11 列 / INSERT 11 个占位符 / row[10] 映射」四处
# 同步原来全靠人眼——`force` 列就是这么加上去的，下次再加列没人看守必踩。
# 下面三条用同一个 psycopg stub 把三处 SQL 抓下来逐位比对。
# ---------------------------------------------------------------------------


def _enrichment_store(monkeypatch) -> tuple[PostgresEnrichmentJobStore, _FakePsycopg]:
    database = _FakePsycopg()
    monkeypatch.setitem(sys.modules, "psycopg", database)
    return PostgresEnrichmentJobStore("postgresql://stub/db"), database


def test_postgres_enrichment_jobs_keep_create_select_and_insert_aligned(monkeypatch) -> None:
    store, database = _enrichment_store(monkeypatch)
    database.select_rows["asset_enrichment_jobs"] = []

    job, deduplicated = store.enqueue("asset-1", "org-001", "cover", force=True)

    create_statement = database.statements("create")[0][0]
    select_statement = database.statements("select")[0][0]
    insert_statement, insert_params = database.statements("insert")[0]

    # 建表：11 列，且 force 必须带着默认值
    assert "force boolean not null default false" in create_statement, create_statement
    create_columns = [
        part.strip().split()[0]
        for part in create_statement.split("(", 1)[1].rsplit(")", 1)[0].split(",")
        if part.strip()
    ]
    assert len(create_columns) == 11, create_columns

    # SELECT / INSERT 必须与建表逐位一致，占位符数 = 参数数 = 11
    select_columns = _select_columns(select_statement)
    assert select_columns == create_columns, (select_columns, create_columns)
    assert select_columns[-1] == "force"
    assert _insert_columns(insert_statement) == select_columns
    assert insert_statement.count("%s") == len(insert_params) == 11
    assert insert_params[-1] is True, f"force 没有落成 True：{insert_params[-1]!r}"
    assert deduplicated is False and job.force is True


def test_postgres_enrichment_jobs_row_mapping_reads_force_from_the_tail(monkeypatch) -> None:
    store, database = _enrichment_store(monkeypatch)
    database.select_rows["asset_enrichment_jobs"] = [
        ("enrich-1", "asset-1", "org-001", "cover", "queued", 0, "", "", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00", True),
    ]

    existing, deduplicated = store.enqueue("asset-1", "org-001", "cover", force=False)

    assert deduplicated is True
    assert existing.force is True, "第 11 列（force）没有映射到 dataclass"
    assert existing.job_id == "enrich-1"
    assert existing.attempts == 0


def test_postgres_enrichment_jobs_plain_enqueue_still_writes_force_false(monkeypatch) -> None:
    store, database = _enrichment_store(monkeypatch)
    database.select_rows["asset_enrichment_jobs"] = []

    store.enqueue("asset-1", "org-001", "cover", force=False)

    _insert_statement, insert_params = database.statements("insert")[0]
    assert insert_params[-1] is False

