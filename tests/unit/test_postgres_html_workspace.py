import sys
import types
import pytest
from apps.api.app.projects.html_service import PostgresHtmlWorkspaceService
pytestmark = pytest.mark.unit

# 三态分离 / 版本审核（2026-11-06）在 runtime_html_versions / runtime_html_projects
# 上新增的列。加列后 PG 侧若漏写 alter 分支会静默错位（K9 / 设计 5.6），
# 这里断言建表 + alter 分支都出现，防止回归。
EXPECTED_VERSION_COLUMNS = (
    "review_state", "created_at", "created_by", "submitted_at",
    "reviewed_at", "reviewed_by", "review_note", "version_number", "content_hash",
)
EXPECTED_PROJECT_COLUMNS = ("active_version_id",)


def test_postgres_html_workspace_initializes_project_history_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    statements = []
    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *_args): return None
        def execute(self, statement, values=None): statements.append(statement)
        def fetchall(self): return []
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *_args): return None
        def cursor(self): return Cursor()
    monkeypatch.setitem(sys.modules, "psycopg", types.SimpleNamespace(connect=lambda _url: Connection()))
    PostgresHtmlWorkspaceService(object(), "postgresql://example")
    assert any("runtime_html_versions" in statement for statement in statements)
    assert any("runtime_html_projects" in statement for statement in statements)
    joined = "\n".join(statements)
    for column in EXPECTED_VERSION_COLUMNS:
        assert f"add column if not exists {column}" in joined, f"missing alter for runtime_html_versions.{column}"
    for column in EXPECTED_PROJECT_COLUMNS:
        assert f"add column if not exists {column}" in joined, f"missing alter for runtime_html_projects.{column}"
