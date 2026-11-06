"""Guard the SQLite / Postgres ledger twins against silent drift.

The Postgres ledger is only exercised when ``POSTGRES_INTEGRATION_URL`` is set,
so a missing override or a stale signature would ship unseen. On Postgres
``self._storage_path`` is always ``None``: a base-class method that branches on
it quietly falls into the in-memory branch, which means "empty report, no
error" rather than a loud failure. These checks need no database at all.
"""

import inspect

from apps.api.app.usage.service import PostgresUsageLedger, UsageLedger


def _postgres_required_methods() -> set[str]:
    """Public base methods whose body branches on ``self._storage_path``.

    That attribute is always ``None`` on the Postgres ledger, so each of these
    must be overridden or it silently runs the in-memory branch. Private helpers
    (``_persist_limit`` …) stay out on purpose: they only exist to serve the base
    class's own SQLite writes and are never called on this backend.

    Derived by reflection instead of a hand-written list — a new storage method
    on the base class is picked up automatically.

    Known blind spot: a new public method that calls ``self._connect()`` without
    mentioning ``self._storage_path`` in its body would not be discovered here.
    Keep the branch explicit (``if self._storage_path:``) in any new data method.
    """
    required = set()
    for name, member in inspect.getmembers(UsageLedger, predicate=inspect.isfunction):
        if name.startswith("_"):
            continue
        if "self._storage_path" in inspect.getsource(member):
            required.add(name)
    return required


def test_postgres_ledger_overrides_every_storage_branching_method() -> None:
    required = _postgres_required_methods()
    # Sanity-check the reflection itself: if it ever stops seeing these, the
    # guard would be vacuously green.
    assert {"list_entries", "entries_in_period", "reserve", "refund", "grant"} <= required
    missing = required - set(PostgresUsageLedger.__dict__)
    assert not missing, f"PostgresUsageLedger 未 override: {sorted(missing)}"


def test_postgres_overrides_accept_every_base_parameter() -> None:
    """A stale signature is how `since`/`until`/`offset` became a 500 on Postgres."""
    for name in sorted(_postgres_required_methods()):
        base = set(inspect.signature(getattr(UsageLedger, name)).parameters)
        postgres = set(inspect.signature(getattr(PostgresUsageLedger, name)).parameters)
        assert base <= postgres, f"{name}: PG 版缺少参数 {sorted(base - postgres)}"


def test_postgres_overrides_do_not_delegate_to_the_base_implementation() -> None:
    """``return super().x()`` looks overridden but still reads the empty list."""
    for name in sorted(_postgres_required_methods()):
        source = inspect.getsource(getattr(PostgresUsageLedger, name))
        assert "super(" not in source, f"{name}: override 只是转调基类，基类会走内存分支"


def test_period_queries_run_sql_and_keep_paging_and_order() -> None:
    for name in ("list_entries", "entries_in_period"):
        source = inspect.getsource(getattr(PostgresUsageLedger, name))
        assert "cursor.execute" in source, f"{name}: 没有真的执行 SQL"
        assert "entry_filters(" in source, f"{name}: 没有复用共享的过滤条件"

    list_source = inspect.getsource(PostgresUsageLedger.list_entries)
    assert "offset %s" in list_source, "list_entries 丢了 offset"
    assert "entry_id desc" in list_source, "Postgres 没有 rowid，排序兜底必须是 entry_id"


def test_postgres_keeps_the_created_at_index_like_sqlite() -> None:
    """Both backends must build the same indexes or the report scans a table."""
    sqlite_source = inspect.getsource(UsageLedger._initialize_storage)
    postgres_source = inspect.getsource(PostgresUsageLedger.__init__)
    for source in (sqlite_source, postgres_source):
        assert "usage_entries_created_at" in source
