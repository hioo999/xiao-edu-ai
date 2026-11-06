"""Backfill the initial-grant audit line for legacy students.

These tests exercise the manual ``POST /usage/admin/backfill-initial-grants``
endpoint and the underlying ``record_initial_grant`` dedup behaviour. They use
synthetic stores only — no production database is touched.
"""

import pytest
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app
from apps.api.app.usage.service import UsageLedger


def legacy_client(tmp_path):
    """An app whose students carry a limit but no ledger entry (legacy state).

    The platform admin and organization admin are kept out of ``student_user_ids``
    so the backfill only ever considers the three learners. ``gamma`` is
    configured with a zero allowance on purpose to cover the "nothing to issue"
    branch.
    """
    auth = AuthService({
        "platform-admin": UserRecord("admin-actor", "org-1", "platform_admin", hash_password("admin-password")),
        "org-admin": UserRecord("org-admin-id", "org-1", "organization_admin", hash_password("admin-password")),
        "alpha": UserRecord("student-alpha", "org-1", "student", hash_password("student-password")),
        "beta": UserRecord("student-beta", "org-1", "student", hash_password("student-password")),
        "gamma": UserRecord("student-gamma", "org-1", "student", hash_password("student-password")),
    })
    ledger = UsageLedger({}, tmp_path / "usage-ledger.db")
    # Legacy state: an allowance exists in usage_limits but no entry was ever written.
    ledger.set_limit("student", "student-alpha", "credits", 50)
    ledger.set_limit("student", "student-beta", "credits", 30)
    ledger.set_limit("student", "student-gamma", "credits", 0)
    client = TestClient(create_app(auth, usage_ledger=ledger))
    admin = client.post("/auth/admin/login", json={"username": "platform-admin", "password": "admin-password"}).json()
    admin_headers = {"Authorization": f"Bearer {admin['accessToken']}"}
    org_admin = client.post("/auth/admin/login", json={"username": "org-admin", "password": "admin-password"}).json()
    org_admin_headers = {"Authorization": f"Bearer {org_admin['accessToken']}"}
    student = client.post("/auth/login", json={"username": "alpha", "password": "student-password"}).json()
    student_headers = {"Authorization": f"Bearer {student['accessToken']}"}
    return client, ledger, admin_headers, org_admin_headers, student_headers


def provisioned_client(tmp_path):
    """An app whose students were created through batch provisioning (have a grant)."""
    ledger = UsageLedger({}, tmp_path / "usage-provisioned.db")
    client = TestClient(create_app(usage_ledger=ledger))
    admin = client.post("/auth/bootstrap-admin", json={"username": "platform-admin", "password": "password123", "organizationId": "org-1"}).json()
    admin_headers = {"Authorization": f"Bearer {admin['accessToken']}"}
    client.post(
        "/organizations/org-1/students/batch",
        headers=admin_headers,
        json={"prefix": "legacy", "count": 3, "classId": "class-1", "initialPassword": "password123", "initialCredits": 40},
    )
    return client, ledger, admin_headers


def grant_entries(ledger: UsageLedger, student_id: str) -> list:
    entries = ledger.list_entries(scope="student", scope_id=student_id, metric="credits", limit=50)
    return [entry for entry in entries if entry.kind == "grant"]


def test_backfill_writes_one_grant_per_legacy_student(tmp_path) -> None:
    client, ledger, admin_headers, _, _ = legacy_client(tmp_path)

    response = client.post("/usage/admin/backfill-initial-grants", headers=admin_headers)

    assert response.status_code == 200
    # alpha (50) and beta (30) are configured with a positive allowance;
    # gamma (0) is configured but has nothing to issue.
    assert response.json() == {"created": 2, "skipped": 1}
    for student_id, amount in (("student-alpha", 50), ("student-beta", 30)):
        grants = grant_entries(ledger, student_id)
        assert len(grants) == 1
        assert grants[0].amount == amount
        assert grants[0].actor_id == "admin-actor"
        # The allowance is untouched: balance/limit still equal the original limit.
        record = ledger.summary("student", student_id)[0]
        assert (record["limit"], record["used"], record["reserved"]) == (amount, 0, 0)


def test_backfill_is_idempotent(tmp_path) -> None:
    client, ledger, admin_headers, _, _ = legacy_client(tmp_path)

    first = client.post("/usage/admin/backfill-initial-grants", headers=admin_headers)
    second = client.post("/usage/admin/backfill-initial-grants", headers=admin_headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == {"created": 2, "skipped": 1}
    # On the second pass every legacy student either already has an entry
    # (alpha, beta) or has a zero allowance (gamma): nothing new is written.
    assert second.json() == {"created": 0, "skipped": 3}
    for student_id in ("student-alpha", "student-beta"):
        grants = grant_entries(ledger, student_id)
        assert [entry.amount for entry in grants] == [50 if student_id == "student-alpha" else 30]
        assert len(grants) == 1


def test_backfill_requires_platform_admin(tmp_path) -> None:
    client, ledger, _, org_admin_headers, student_headers = legacy_client(tmp_path)

    as_org_admin = client.post("/usage/admin/backfill-initial-grants", headers=org_admin_headers)
    as_student = client.post("/usage/admin/backfill-initial-grants", headers=student_headers)

    assert as_org_admin.status_code == 403
    assert as_student.status_code == 403
    # The rejected calls must not have written anything.
    for student_id in ("student-alpha", "student-beta", "student-gamma"):
        assert grant_entries(ledger, student_id) == []


def test_backfill_skips_already_provisioned_students(tmp_path) -> None:
    client, ledger, admin_headers = provisioned_client(tmp_path)

    response = client.post("/usage/admin/backfill-initial-grants", headers=admin_headers)

    assert response.status_code == 200
    # Batch provisioning already wrote a grant line for every student.
    assert response.json() == {"created": 0, "skipped": 3}
    for index in range(1, 4):
        student_id = f"legacy-00{index}"
        grants = grant_entries(ledger, student_id)
        assert len(grants) == 1
        assert grants[0].amount == 40


def test_record_initial_grant_backfill_behaviour(tmp_path) -> None:
    """Unit-level check that mirrors what the endpoint loops over."""
    ledger = UsageLedger({}, tmp_path / "usage-unit.db")
    ledger.set_limit("student", "student-1", "credits", 25)
    ledger.set_limit("student", "student-2", "credits", 0)

    # The configured, positive student gets one grant; the zero-allowance one is skipped.
    first = ledger.record_initial_grant("student", "student-1", "credits", 25, actor_id="admin-actor")
    second = ledger.record_initial_grant("student", "student-2", "credits", 0, actor_id="admin-actor")

    assert first is not None and first.amount == 25
    assert second is None
    # Re-running on the configured student is a no-op (dedup guard).
    assert ledger.record_initial_grant("student", "student-1", "credits", 99, actor_id="admin-actor") is None
    assert [entry.amount for entry in grant_entries(ledger, "student-1")] == [25]
    assert grant_entries(ledger, "student-2") == []
