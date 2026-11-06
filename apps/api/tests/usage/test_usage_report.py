"""Cost attribution report: organization → class → student over a time window.

The ledger is append-only, so every fixture writes rows straight into
``usage_entries`` with an explicit ``created_at`` — that is the only way to
simulate charges and refunds happening on different days.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.main import create_app
from apps.api.app.models.registry import ProviderRegistry, SecretVault
from apps.api.app.usage.report import period_bounds
from apps.api.app.usage.service import UsageLedger, entry_filters


ORG_ONE = "org-1"
ORG_TWO = "org-2"


def _seed_membership(db: Path, student_id: str, class_id: str, organization_id: str, joined_at: str, left_at: str | None = None) -> None:
    with sqlite3.connect(db) as connection:
        connection.execute(
            "insert into classroom_memberships values (?, ?, ?, ?, ?, ?)",
            (student_id, organization_id, class_id, joined_at, left_at, "transfer"),
        )


def _seed_entry(
    db: Path,
    *,
    entry_id: str,
    student_id: str,
    kind: str,
    amount: int,
    created_at: str,
    metric: str = "credits",
    reference: str = "",
) -> None:
    """A charge is stored negative; a refund is stored positive."""
    with sqlite3.connect(db) as connection:
        connection.execute(
            "insert into usage_entries values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (entry_id, "student", student_id, metric, amount, kind, "", reference, "", "test", created_at),
        )


def build_platform(
    tmp_path: Path,
    *,
    extra_memberships: list[tuple[str, str, str, str]] | None = None,
    register_classes: bool = True,
):
    db = tmp_path / "platform.db"
    # Create the classroom schema, then load it back through the real manager so
    # the report reads memberships exactly like production does.
    AssistanceManager(db)
    _seed_membership(db, "learner-a", "class-a", ORG_ONE, "2026-11-02T00:00:00+00:00", "2026-11-04T00:00:00+00:00")
    _seed_membership(db, "learner-a", "class-b", ORG_ONE, "2026-11-04T00:00:00+00:00", None)
    for student_id, class_id, organization_id, joined_at in extra_memberships or []:
        _seed_membership(db, student_id, class_id, organization_id, joined_at)
    classrooms = AssistanceManager(db)
    if register_classes:
        classrooms.create("class-a", ORG_ONE)
        classrooms.create("class-b", ORG_ONE)

    auth = AuthService(
        {
            "root": UserRecord("root", ORG_ONE, "platform_admin", hash_password("root-password")),
            "teacher-one": UserRecord("teacher-one", ORG_ONE, "organization_admin", hash_password("teacher-password")),
            "teacher-two": UserRecord("teacher-two", ORG_TWO, "organization_admin", hash_password("teacher-password")),
            "learner-a": UserRecord("learner-a", ORG_ONE, "student", hash_password("student-password"), class_id="class-b"),
            "learner-b": UserRecord("learner-b", ORG_ONE, "student", hash_password("student-password")),
            "learner-c": UserRecord("learner-c", ORG_ONE, "student", hash_password("student-password"), class_id="class-b"),
            "learner-d": UserRecord("learner-d", ORG_ONE, "student", hash_password("student-password"), class_id="class-a"),
            "learner-x": UserRecord("learner-x", ORG_TWO, "student", hash_password("student-password"), class_id="class-x"),
        },
        storage_path=db,
    )
    usage = UsageLedger({}, db)
    registry = ProviderRegistry(SecretVault(Fernet.generate_key()))
    client = TestClient(create_app(auth, registry, usage_ledger=usage, assistance_manager=classrooms))
    return client, usage, db


def headers_for(client: TestClient, username: str, password: str) -> dict[str, str]:
    """Staff sign in through /auth/admin/login; students through /auth/login."""
    response = client.post("/auth/admin/login", json={"username": username, "password": password})
    if response.status_code != 200:
        response = client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


def report(client: TestClient, headers: dict[str, str], **params: str) -> dict[str, object]:
    response = client.get("/usage/report", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_report_counts_only_the_credit_ledger(tmp_path: Path) -> None:
    """Capability meters share the table but are a different currency."""
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-credit", student_id="learner-a", kind="charge", amount=-30, created_at="2026-11-03T04:00:00+00:00")
    _seed_entry(db, entry_id="charge-image", student_id="learner-a", kind="charge", amount=-500, created_at="2026-11-03T05:00:00+00:00", metric="image")
    body = report(client, headers_for(client, "teacher-one", "teacher-password"), scope="organization", **{"from": "2026-11-01", "to": "2026-11-30"})
    assert body["total"] == {"charged": 30, "refunded": 0, "net": 30}
    assert body["unit"] == "credits"


def test_net_is_charged_minus_refunded(tmp_path: Path) -> None:
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-1", student_id="learner-a", kind="charge", amount=-120, created_at="2026-11-02T04:00:00+00:00")
    _seed_entry(db, entry_id="refund-1", student_id="learner-a", kind="refund", amount=8, created_at="2026-11-02T06:00:00+00:00", reference="charge-1")
    body = report(client, headers_for(client, "teacher-one", "teacher-password"), scope="organization", **{"from": "2026-11-01", "to": "2026-11-06"})
    assert body["total"] == {"charged": 120, "refunded": 8, "net": 112}


def test_class_scope_ignores_charges_from_other_classes(tmp_path: Path) -> None:
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-a", student_id="learner-a", kind="charge", amount=-40, created_at="2026-11-03T04:00:00+00:00")
    _seed_entry(db, entry_id="charge-b", student_id="learner-a", kind="charge", amount=-10, created_at="2026-11-05T04:00:00+00:00")
    _seed_entry(db, entry_id="charge-c", student_id="learner-b", kind="charge", amount=-7, created_at="2026-11-03T04:00:00+00:00")
    body = report(client, headers_for(client, "teacher-one", "teacher-password"), scope="class", scopeId="class-a", groupBy="student", **{"from": "2026-11-01", "to": "2026-11-06"})
    assert body["total"] == {"charged": 40, "refunded": 0, "net": 40}
    assert [row["key"] for row in body["rows"]] == ["learner-a"]


def test_class_report_does_not_mix_tenants_sharing_a_class_id(tmp_path: Path) -> None:
    """Two tenants may both call a class "class-a"; an unregistered class must not merge them."""
    client, _, db = build_platform(
        tmp_path,
        register_classes=False,
        extra_memberships=[("learner-x", "class-a", ORG_TWO, "2026-11-01T00:00:00+00:00")],
    )
    _seed_entry(db, entry_id="charge-own", student_id="learner-a", kind="charge", amount=-3, created_at="2026-11-03T04:00:00+00:00")
    _seed_entry(db, entry_id="charge-foreign", student_id="learner-x", kind="charge", amount=-99, created_at="2026-11-03T04:00:00+00:00")
    body = report(client, headers_for(client, "teacher-one", "teacher-password"), scope="class", scopeId="class-a", **{"from": "2026-11-01", "to": "2026-11-06"})
    assert body["total"]["charged"] == 3


def test_platform_admin_can_read_any_class(tmp_path: Path) -> None:
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-a", student_id="learner-a", kind="charge", amount=-40, created_at="2026-11-03T04:00:00+00:00")
    body = report(client, headers_for(client, "root", "root-password"), scope="class", scopeId="class-a", **{"from": "2026-11-01", "to": "2026-11-06"})
    assert body["total"]["charged"] == 40


def test_group_by_student_keys_rows_by_student_name(tmp_path: Path) -> None:
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-1", student_id="learner-a", kind="charge", amount=-5, created_at="2026-11-02T04:00:00+00:00")
    body = report(client, headers_for(client, "teacher-one", "teacher-password"), scope="organization", groupBy="student", **{"from": "2026-11-01", "to": "2026-11-06"})
    assert body["rows"] == [{"key": "learner-a", "name": "learner-a", "count": 1, "charged": 5, "refunded": 0, "net": 5, "basis": "membership"}]


def test_refund_lands_in_the_period_it_happened(tmp_path: Path) -> None:
    """A period that was already reported must not be rewritten by a later refund."""
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-1", student_id="learner-a", kind="charge", amount=-8, created_at="2026-11-01T04:00:00+00:00")
    _seed_entry(db, entry_id="refund-1", student_id="learner-a", kind="refund", amount=8, created_at="2026-11-06T04:00:00+00:00", reference="charge-1")
    headers = headers_for(client, "teacher-one", "teacher-password")

    first = report(client, headers, scope="organization", **{"from": "2026-11-01", "to": "2026-11-01"})
    assert first["total"] == {"charged": 8, "refunded": 0, "net": 8}

    later = report(client, headers, scope="organization", **{"from": "2026-11-06", "to": "2026-11-06"})
    assert later["total"] == {"charged": 0, "refunded": 8, "net": -8}


def test_charge_is_attributed_to_the_class_the_student_was_in(tmp_path: Path) -> None:
    """Transferred on 11-04: a charge on 11-03 belongs to the old class."""
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-1", student_id="learner-a", kind="charge", amount=-40, created_at="2026-11-03T04:00:00+00:00")
    _seed_entry(db, entry_id="charge-2", student_id="learner-a", kind="charge", amount=-10, created_at="2026-11-05T04:00:00+00:00")
    body = report(client, headers_for(client, "teacher-one", "teacher-password"), scope="organization", groupBy="class", **{"from": "2026-11-01", "to": "2026-11-06"})
    rows = {row["key"]: row for row in body["rows"]}
    assert rows["class-a"]["charged"] == 40
    assert rows["class-a"]["count"] == 1
    assert rows["class-b"]["charged"] == 10


def test_student_without_a_class_falls_into_unassigned(tmp_path: Path) -> None:
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-1", student_id="learner-b", kind="charge", amount=-7, created_at="2026-11-03T04:00:00+00:00")
    body = report(client, headers_for(client, "teacher-one", "teacher-password"), scope="organization", groupBy="class", **{"from": "2026-11-01", "to": "2026-11-06"})
    assert body["rows"] == [{"key": "unassigned", "name": "未分班", "count": 1, "charged": 7, "refunded": 0, "net": 7, "basis": "unassigned"}]


def test_attribution_basis_says_whether_the_class_was_recorded_or_guessed(tmp_path: Path) -> None:
    """learner-c has no membership history, so its class comes from today's roster."""
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-history", student_id="learner-a", kind="charge", amount=-4, created_at="2026-11-03T04:00:00+00:00")
    _seed_entry(db, entry_id="charge-guess", student_id="learner-c", kind="charge", amount=-6, created_at="2026-11-03T04:00:00+00:00")
    body = report(client, headers_for(client, "teacher-one", "teacher-password"), scope="organization", groupBy="class", **{"from": "2026-11-01", "to": "2026-11-06"})
    basis = {row["key"]: row["basis"] for row in body["rows"]}
    assert basis["class-a"] == "membership"
    assert basis["class-b"] == "current_class"


def test_a_row_reports_its_weakest_attribution_basis(tmp_path: Path) -> None:
    """A guessed line must not hide behind a precise one in the same row."""
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-history", student_id="learner-a", kind="charge", amount=-4, created_at="2026-11-05T04:00:00+00:00")
    _seed_entry(db, entry_id="charge-guess", student_id="learner-c", kind="charge", amount=-6, created_at="2026-11-05T04:00:00+00:00")
    body = report(client, headers_for(client, "teacher-one", "teacher-password"), scope="organization", groupBy="class", **{"from": "2026-11-01", "to": "2026-11-06"})
    rows = {row["key"]: row for row in body["rows"]}
    assert rows["class-b"]["charged"] == 10
    assert rows["class-b"]["count"] == 2
    assert rows["class-b"]["basis"] == "current_class"


def test_report_is_forbidden_across_organizations(tmp_path: Path) -> None:
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-1", student_id="learner-a", kind="charge", amount=40, created_at="2026-11-03T04:00:00+00:00")
    outsider = headers_for(client, "teacher-two", "teacher-password")
    for params in (
        {"scope": "class", "scopeId": "class-a"},
        {"scope": "student", "scopeId": "learner-a"},
        {"scope": "organization", "scopeId": ORG_ONE},
    ):
        response = client.get("/usage/report", headers=outsider, params={**params, "from": "2026-11-01", "to": "2026-11-06"})
        assert response.status_code == 403, params


def test_ledger_pages_by_period_and_offset(tmp_path: Path) -> None:
    """`until` is an inclusive right edge: the whole last day counts."""
    _, usage, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-1", student_id="learner-a", kind="charge", amount=-1, created_at="2026-11-01T04:00:00+00:00")
    _seed_entry(db, entry_id="charge-2", student_id="learner-a", kind="charge", amount=-2, created_at="2026-11-02T04:00:00+00:00")
    _seed_entry(db, entry_id="charge-3", student_id="learner-a", kind="charge", amount=-3, created_at="2026-11-03T23:59:00+00:00")

    first = usage.list_entries(scope="student", scope_id="learner-a", metric="credits", limit=2, since="2026-11-01", until="2026-11-03")
    second = usage.list_entries(scope="student", scope_id="learner-a", metric="credits", limit=2, offset=2, since="2026-11-01", until="2026-11-03")
    assert [entry.entry_id for entry in first] == ["charge-3", "charge-2"]
    assert [entry.entry_id for entry in second] == ["charge-1"]

    narrowed = usage.list_entries(scope="student", scope_id="learner-a", metric="credits", since="2026-11-03", until="2026-11-03")
    assert [entry.entry_id for entry in narrowed] == ["charge-3"]


def test_entries_endpoint_accepts_period_and_offset(tmp_path: Path) -> None:
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-1", student_id="learner-a", kind="charge", amount=-1, created_at="2026-11-01T04:00:00+00:00")
    _seed_entry(db, entry_id="charge-2", student_id="learner-a", kind="charge", amount=-2, created_at="2026-11-02T04:00:00+00:00")
    headers = headers_for(client, "teacher-one", "teacher-password")
    payload = client.get(
        "/usage/entries",
        headers=headers,
        params={"scope": "student", "scope_id": "learner-a", "limit": 1, "offset": 1, "since": "2026-11-01", "until": "2026-11-02"},
    ).json()
    assert [entry["entryId"] for entry in payload["entries"]] == ["charge-1"]


def test_entries_endpoint_reads_date_only_filters_as_beijing_days(tmp_path: Path) -> None:
    """The ledger table and the cost report share one definition of "a day"."""
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-late", student_id="learner-a", kind="charge", amount=-1, created_at="2026-11-05T23:30:00+00:00")
    headers = headers_for(client, "teacher-one", "teacher-password")

    def ids(day: str) -> list[str]:
        payload = client.get(
            "/usage/entries",
            headers=headers,
            params={"scope": "student", "scope_id": "learner-a", "since": day, "until": day},
        ).json()
        return [entry["entryId"] for entry in payload["entries"]]

    assert ids("2026-11-06") == ["charge-late"]
    assert ids("2026-11-05") == []


def test_entries_endpoint_rejects_an_unparseable_date(tmp_path: Path) -> None:
    """Date-only filters are parsed server-side, so garbage is a 422, not an empty page.

    This used to be a silent empty result; the Beijing-day conversion needs a real
    calendar date, and quietly showing "no ledger lines" for a typo reads like an
    accounting answer. ``2026-13-99`` is exactly ten characters, so it is treated as
    a calendar day and then fails to parse.
    """
    client, _, _ = build_platform(tmp_path)
    response = client.get(
        "/usage/entries",
        headers=headers_for(client, "teacher-one", "teacher-password"),
        params={"scope": "student", "scope_id": "learner-a", "since": "2026-13-99"},
    )
    assert response.status_code == 422
    assert "invalid date" in str(response.json()["detail"])


def test_my_credit_entries_rejects_an_unparseable_date(tmp_path: Path) -> None:
    """The learner's own history shares the filter, so it must fail the same way."""
    client, _, _ = build_platform(tmp_path)
    response = client.get(
        "/usage/credits/mine/entries",
        headers=headers_for(client, "learner-a", "student-password"),
        params={"since": "2026-13-99"},
    )
    assert response.status_code == 422
    assert "invalid date" in str(response.json()["detail"])


def test_period_bounds_turn_a_beijing_day_into_a_utc_window() -> None:
    """A bare date is a local calendar day, so 00:00 Beijing is 16:00 UTC before."""
    start_bound, until_bound, before_bound = period_bounds("2026-11-06", "2026-11-06")
    assert start_bound == "2026-11-05T16:00:00"
    assert until_bound is None
    assert before_bound == "2026-11-06T16:00:00"


@pytest.mark.parametrize(
    ("since", "until"),
    [
        ("2026-11-01", "2026-11-30"),
        ("2026-11-01", None),
        (None, "2026-11-30"),
        (None, None),
        ("2026-11-01T00:00:00+00:00", "2026-11-30T23:59:59+00:00"),
        ("2026-11-01", "2026-11-30T23:59:59+00:00"),
    ],
)
def test_period_bounds_never_return_two_upper_bounds(since: str | None, until: str | None) -> None:
    """``entry_filters`` rejects ``until`` together with ``before``.

    Returning both would turn every dated ledger query — the admin table and the
    learner's own history alike — into a flat 422, so the invariant is pinned on
    the function itself instead of only through the route's status code.
    """
    start_bound, until_bound, before_bound = period_bounds(since, until)
    assert not (until_bound and before_bound)
    # The triple also has to survive the WHERE builder shared by both backends,
    # and it must produce at most one upper bound — never a silently doubled one.
    clause, params = entry_filters(metric="credits", since=start_bound, until=until_bound, before=before_bound)
    assert clause.startswith(" where metric = ?")
    assert clause.count("created_at <") == int(bool(until_bound or before_bound))
    assert len(params) == 1 + int(bool(start_bound)) + int(bool(until_bound or before_bound))


@pytest.mark.parametrize("bad_period", [{"from": "2026-11-09", "to": "2026-11-01"}, {"from": "11/01/2026"}])
def test_invalid_periods_are_rejected(tmp_path: Path, bad_period: dict[str, str]) -> None:
    client, _, _ = build_platform(tmp_path)
    response = client.get("/usage/report", headers=headers_for(client, "teacher-one", "teacher-password"), params={"scope": "organization", **bad_period})
    assert response.status_code == 422


def test_day_boundaries_follow_beijing_time(tmp_path: Path) -> None:
    """07:30 Beijing is 23:30 UTC the day before — it must land on the Beijing day."""
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-1", student_id="learner-a", kind="charge", amount=-9, created_at="2026-11-05T23:30:00+00:00")
    headers = headers_for(client, "teacher-one", "teacher-password")

    beijing_day = report(client, headers, scope="organization", **{"from": "2026-11-06", "to": "2026-11-06"})
    assert beijing_day["total"]["charged"] == 9

    previous_day = report(client, headers, scope="organization", **{"from": "2026-11-05", "to": "2026-11-05"})
    assert previous_day["total"]["charged"] == 0


def test_default_period_is_the_current_month(tmp_path: Path) -> None:
    client, _, _ = build_platform(tmp_path)
    body = report(client, headers_for(client, "teacher-one", "teacher-password"), scope="organization")
    today = datetime.now(timezone(timedelta(hours=8))).date()
    assert body["from"] == today.replace(day=1).isoformat()
    assert body["to"] == today.isoformat()
    assert body["rows"] == []
    assert body["total"] == {"charged": 0, "refunded": 0, "net": 0}


# --- The two spellings of the scope owner -------------------------------
#
# Responses are camelCase, so a caller echoing ``scopeId`` back must be
# understood. The routes used to read only ``scope_id`` on two of the three
# endpoints: the camelCase caller was ignored and, worse, silently widened to
# the organization and answered with an empty table — a 200 that reads like
# "this student spent nothing". These tests assert on the data, not on 200.


def test_summary_understands_camel_case_scope_id(tmp_path: Path) -> None:
    client, usage, _ = build_platform(tmp_path)
    usage.set_limit("student", "learner-a", "credits", 12)
    response = client.get(
        "/usage/summary",
        headers=headers_for(client, "root", "root-password"),
        params={"scope": "student", "scopeId": "learner-a"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scopeId"] == "learner-a"
    # Not just 200: before the fix this came back as {"scope": "student",
    # "scopeId": "org-1", "metrics": []} with status 200.
    assert body["metrics"] == [{"metric": "credits", "limit": 12, "used": 0, "reserved": 0}]


def test_entries_understands_camel_case_scope_id(tmp_path: Path) -> None:
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-camel", student_id="learner-a", kind="charge", amount=-5, created_at="2026-11-03T04:00:00+00:00")
    response = client.get(
        "/usage/entries",
        headers=headers_for(client, "teacher-one", "teacher-password"),
        params={"scope": "student", "scopeId": "learner-a"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scopeId"] == "learner-a"
    assert [entry["entryId"] for entry in body["entries"]] == ["charge-camel"]


def test_both_scope_id_spellings_still_work(tmp_path: Path) -> None:
    """Regression guard: the snake_case callers that work today must keep working."""
    client, usage, db = build_platform(tmp_path)
    usage.set_limit("student", "learner-a", "credits", 9)
    _seed_entry(db, entry_id="charge-snake", student_id="learner-a", kind="charge", amount=-5, created_at="2026-11-03T04:00:00+00:00")
    headers = headers_for(client, "root", "root-password")

    summary = client.get("/usage/summary", headers=headers, params={"scope": "student", "scope_id": "learner-a"})
    entries = client.get("/usage/entries", headers=headers, params={"scope": "student", "scope_id": "learner-a"})
    assert summary.json()["metrics"] == [{"metric": "credits", "limit": 9, "used": 0, "reserved": 0}]
    assert [entry["entryId"] for entry in entries.json()["entries"]] == ["charge-snake"]

    # The same owner under both spellings is one owner, not a conflict.
    both = client.get("/usage/entries", headers=headers, params={"scope": "student", "scope_id": "learner-a", "scopeId": "learner-a"})
    assert both.status_code == 200, both.text
    assert both.json()["scopeId"] == "learner-a"


def test_student_scope_without_an_id_is_a_request_error(tmp_path: Path) -> None:
    """Never answer a student query with the organization's ledger."""
    client, _, _ = build_platform(tmp_path)
    headers = headers_for(client, "root", "root-password")

    summary = client.get("/usage/summary", headers=headers, params={"scope": "student"})
    entries = client.get("/usage/entries", headers=headers, params={"scope": "student"})
    assert summary.status_code == 422, summary.text
    assert entries.status_code == 422, entries.text
    assert "scope=student" in summary.json()["detail"]
    assert "scope=student" in entries.json()["detail"]
    # And it must not have answered with the organization's (empty) ledger.
    assert "metrics" not in summary.json()

    class_scope = client.get("/usage/entries", headers=headers, params={"scope": "class"})
    assert class_scope.status_code == 422, class_scope.text
    assert "scope=class" in class_scope.json()["detail"]

    # organization keeps its fallback: that is a real default, not a guess.
    organization = client.get("/usage/entries", headers=headers, params={"scope": "organization"})
    assert organization.status_code == 200, organization.text
    assert organization.json()["scopeId"] == ORG_ONE


@pytest.mark.parametrize(
    "params",
    [
        {"scope": "student", "scope_id": "learner-a", "scopeId": "learner-b"},
        {"scope": "student", "scope_id": "learner-a", "scopeId": "org-1"},
    ],
)
def test_conflicting_scope_id_spellings_are_rejected(tmp_path: Path, params: dict[str, str]) -> None:
    """Two different owners in one request is ambiguous; never pick one silently."""
    client, usage, _ = build_platform(tmp_path)
    usage.set_limit("student", "learner-a", "credits", 4)
    headers = headers_for(client, "root", "root-password")

    summary = client.get("/usage/summary", headers=headers, params=params)
    entries = client.get("/usage/entries", headers=headers, params=params)
    assert summary.status_code == 422, summary.text
    assert entries.status_code == 422, entries.text
    assert "scope_id" in summary.json()["detail"] and "scopeId" in summary.json()["detail"]


# --- /usage/report joins the same owner contract -----------------------
#
# /summary and /entries already read both spellings through resolve_scope_id +
# path_scope_id. /report used to declare only ``scopeId``, so the snake_case
# owner was ignored. These tests assert on the resolved owner/data, not on 200.


def test_report_accepts_snake_case_scope_id(tmp_path: Path) -> None:
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-report-snake", student_id="learner-a", kind="charge", amount=-11, created_at="2026-11-03T04:00:00+00:00")
    response = client.get(
        "/usage/report",
        headers=headers_for(client, "teacher-one", "teacher-password"),
        params={"scope": "student", "scope_id": "learner-a", "from": "2026-11-01", "to": "2026-11-06"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scopeId"] == "learner-a"
    # Not just 200: before the fix the snake_case owner was ignored and the
    # student read was rejected instead of answered for this owner.
    assert body["total"] == {"charged": 11, "refunded": 0, "net": 11}


def test_report_accepts_both_scope_id_spellings_when_they_agree(tmp_path: Path) -> None:
    """One owner under both spellings is one owner, not a conflict."""
    client, _, db = build_platform(tmp_path)
    _seed_entry(db, entry_id="charge-report-both", student_id="learner-a", kind="charge", amount=-13, created_at="2026-11-03T04:00:00+00:00")
    response = client.get(
        "/usage/report",
        headers=headers_for(client, "teacher-one", "teacher-password"),
        params={"scope": "student", "scope_id": "learner-a", "scopeId": "learner-a", "from": "2026-11-01", "to": "2026-11-06"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["scopeId"] == "learner-a"
    assert response.json()["total"]["charged"] == 13


def test_report_rejects_conflicting_scope_id_spellings(tmp_path: Path) -> None:
    """Two different owners in one request is ambiguous; never pick one silently."""
    client, _, _ = build_platform(tmp_path)
    response = client.get(
        "/usage/report",
        headers=headers_for(client, "root", "root-password"),
        params={"scope": "student", "scope_id": "learner-a", "scopeId": "learner-b"},
    )
    assert response.status_code == 422, response.text
    detail = str(response.json()["detail"])
    assert "scope_id" in detail and "scopeId" in detail


def test_report_student_and_class_scope_require_an_id(tmp_path: Path) -> None:
    """Never widen a student/class read to the organization; keep its default for organization."""
    client, _, _ = build_platform(tmp_path)
    headers = headers_for(client, "root", "root-password")

    for scope in ("student", "class"):
        response = client.get("/usage/report", headers=headers, params={"scope": scope})
        assert response.status_code == 422, response.text
        assert f"scope={scope}" in response.json()["detail"]

    organization = client.get("/usage/report", headers=headers, params={"scope": "organization"})
    assert organization.status_code == 200, organization.text
    # The response body keeps its camelCase keys; only the query contract changed.
    assert organization.json()["scopeId"] == ORG_ONE

