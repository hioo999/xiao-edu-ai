"""Credit ledger: append-only entries, refunds and their HTTP surface."""

import pytest
from fastapi.testclient import TestClient

from apps.api.app.main import create_app
from apps.api.app.usage.service import UsageEntry, UsageLedger


def ledger_at(path) -> UsageLedger:
    return UsageLedger({}, path)


def entries_of(ledger: UsageLedger, scope_id: str = "student-1") -> list[UsageEntry]:
    return ledger.list_entries(scope="student", scope_id=scope_id, metric="credits", limit=200)


def charge_for(ledger: UsageLedger, scope_id: str = "student-1") -> UsageEntry:
    charge = next((entry for entry in entries_of(ledger, scope_id) if entry.kind == "charge"), None)
    assert charge is not None, "expected a charge entry"
    return charge


def test_grant_writes_positive_grant_entry(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    entry = ledger.grant("student", "student-1", "credits", 20, actor_id="admin-1", note="首次发放")

    assert entry.kind == "grant"
    assert entry.amount == 20
    assert entry.actor_id == "admin-1"
    assert entry.note == "首次发放"
    assert entry.created_at
    assert entries_of(ledger) == [entry]
    assert ledger.summary("student", "student-1") == [{"metric": "credits", "limit": 20, "used": 0, "reserved": 0}]


def test_grant_entries_are_append_only_and_accumulate(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    ledger.grant("student", "student-1", "credits", 5)
    ledger.grant("student", "student-1", "credits", 7)

    assert [entry.amount for entry in entries_of(ledger)] == [7, 5]
    assert ledger.summary("student", "student-1")[0]["limit"] == 12


def test_finalize_amount_writes_negative_charge_entry(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    ledger.grant("student", "student-1", "credits", 20)
    ledger.reserve("student", "student-1", "credits", 8, reservation_id="job-1")
    ledger.finalize_amount("job-1", 6)

    charge = charge_for(ledger)
    assert charge.kind == "charge"
    assert charge.amount == -6
    assert charge.reservation_id == "job-1"
    assert ledger.committed("student", "student-1", "credits") == 6
    assert ledger.summary("student", "student-1") == [{"metric": "credits", "limit": 20, "used": 6, "reserved": 0}]


def test_settling_the_same_reservation_twice_writes_one_charge_entry(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    ledger.grant("student", "student-1", "credits", 20)
    ledger.reserve("student", "student-1", "credits", 5, reservation_id="job-1")
    ledger.finalize("job-1")
    ledger.finalize_amount("job-1", 5)

    charges = [entry for entry in entries_of(ledger) if entry.kind == "charge"]
    assert len(charges) == 1
    assert ledger.committed("student", "student-1", "credits") == 5


def test_partial_refund_restores_balance_and_appends_refund_entry(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    ledger.grant("student", "student-1", "credits", 20)
    ledger.reserve("student", "student-1", "credits", 8, reservation_id="job-1")
    ledger.finalize_amount("job-1", 6)
    charge = charge_for(ledger)

    refund = ledger.refund(charge.entry_id, 2, reason="生成失败", actor_id="admin-1", request_id="refund-request-1")

    assert refund.kind == "refund"
    assert refund.amount == 2
    assert refund.reference == charge.entry_id
    assert refund.entry_id == "refund-request-1"
    assert {(entry.kind, entry.amount) for entry in entries_of(ledger)} == {("grant", 20), ("charge", -6), ("refund", 2)}
    assert len(entries_of(ledger)) == 3
    assert ledger.summary("student", "student-1") == [{"metric": "credits", "limit": 20, "used": 4, "reserved": 0}]
    assert ledger.refunded_total(charge.entry_id) == 2


def test_full_refund_returns_balance_to_granted_total(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    ledger.grant("student", "student-1", "credits", 20)
    ledger.reserve("student", "student-1", "credits", 8, reservation_id="job-1")
    ledger.finalize_amount("job-1", 6)
    charge = charge_for(ledger)

    ledger.refund(charge.entry_id, 6, reason="整笔退回")

    assert ledger.committed("student", "student-1", "credits") == 0
    assert ledger.summary("student", "student-1") == [{"metric": "credits", "limit": 20, "used": 0, "reserved": 0}]
    assert ledger.refunded_total(charge.entry_id) == 6


def test_refund_beyond_the_original_charge_is_rejected(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    ledger.grant("student", "student-1", "credits", 20)
    ledger.reserve("student", "student-1", "credits", 8, reservation_id="job-1")
    ledger.finalize_amount("job-1", 6)
    charge = charge_for(ledger)
    ledger.refund(charge.entry_id, 4)

    with pytest.raises(ValueError, match="refund exceeds the original charge"):
        ledger.refund(charge.entry_id, 3)
    assert ledger.refunded_total(charge.entry_id) == 4
    assert len(entries_of(ledger)) == 3


def test_only_charge_entries_can_be_refunded(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    grant = ledger.grant("student", "student-1", "credits", 20)

    with pytest.raises(ValueError, match="only charge entries can be refunded"):
        ledger.refund(grant.entry_id, 5)
    with pytest.raises(KeyError):
        ledger.refund("missing-entry", 1)
    assert entries_of(ledger) == [grant]


def test_refund_request_id_is_idempotent(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    ledger.grant("student", "student-1", "credits", 20)
    ledger.reserve("student", "student-1", "credits", 8, reservation_id="job-1")
    ledger.finalize_amount("job-1", 6)
    charge = charge_for(ledger)

    first = ledger.refund(charge.entry_id, 3, request_id="refund-abc")
    second = ledger.refund(charge.entry_id, 3, request_id="refund-abc")

    assert first == second
    assert len([entry for entry in entries_of(ledger) if entry.kind == "refund"]) == 1
    assert ledger.committed("student", "student-1", "credits") == 3


def test_ledger_invariant_matches_committed_total(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    ledger.grant("student", "student-1", "credits", 30)
    for index, quoted in enumerate((8, 12), start=1):
        ledger.reserve("student", "student-1", "credits", quoted, reservation_id=f"job-{index}")
        ledger.finalize_amount(f"job-{index}", quoted - 2)
    charges = [entry for entry in entries_of(ledger) if entry.kind == "charge"]
    ledger.refund(charges[0].entry_id, 3)
    ledger.refund(charges[1].entry_id, 1)

    committed, entries_net, gap = ledger.ledger_invariant("student", "student-1", "credits")

    assert (committed, entries_net, gap) == (12, 12, 0)
    assert committed == entries_net + gap
    assert committed == ledger.committed("student", "student-1", "credits")


def test_in_memory_ledger_keeps_the_same_entry_semantics() -> None:
    ledger = UsageLedger({})
    ledger.grant("student", "student-1", "credits", 10)
    ledger.reserve("student", "student-1", "credits", 8, reservation_id="job-1")
    ledger.finalize("job-1")
    charge = next(entry for entry in ledger.list_entries(scope="student", scope_id="student-1") if entry.kind == "charge")
    ledger.refund(charge.entry_id, 8)

    assert [entry.kind for entry in reversed(ledger.list_entries(scope="student", scope_id="student-1"))] == ["grant", "charge", "refund"]
    assert ledger.ledger_invariant("student", "student-1", "credits") == (0, 0, 0)
    assert ledger.summary("student", "student-1") == [{"metric": "credits", "limit": 10, "used": 0, "reserved": 0}]


def test_initial_grant_is_written_once_and_never_accumulates_the_limit(tmp_path) -> None:
    ledger = ledger_at(tmp_path / "usage.db")
    ledger.set_limit("student", "student-1", "credits", 50)

    first = ledger.record_initial_grant("student", "student-1", "credits", 50, actor_id="admin-1")

    assert first is not None
    assert (first.kind, first.amount, first.note, first.actor_id) == ("grant", 50, "初始积分", "admin-1")
    # The allowance stays an overwrite: recording the grant must not double it.
    assert ledger.summary("student", "student-1") == [{"metric": "credits", "limit": 50, "used": 0, "reserved": 0}]
    assert ledger.record_initial_grant("student", "student-1", "credits", 80, actor_id="admin-1") is None
    assert [entry.amount for entry in entries_of(ledger)] == [50]


def test_initial_grant_is_deduplicated_in_memory_too() -> None:
    ledger = UsageLedger({})
    ledger.set_limit("student", "student-1", "credits", 12)

    assert ledger.record_initial_grant("student", "student-1", "credits", 12) is not None
    assert ledger.record_initial_grant("student", "student-1", "credits", 12) is None
    assert ledger.record_initial_grant("student", "student-1", "credits", 0) is None
    assert [entry.amount for entry in entries_of(ledger)] == [12]
    assert ledger.summary("student", "student-1") == [{"metric": "credits", "limit": 12, "used": 0, "reserved": 0}]


class CreditConsole:
    """Two organizations, one org admin, two students, and a shared ledger."""

    def __init__(self, tmp_path) -> None:
        self.ledger = UsageLedger({}, tmp_path / "usage-ledger.db")
        self.client = TestClient(create_app(usage_ledger=self.ledger))
        admin = self.client.post("/auth/bootstrap-admin", json={"username": "platform-admin", "password": "password123", "organizationId": "org-1"}).json()
        self.platform_headers = {"Authorization": f"Bearer {admin['accessToken']}"}
        self.client.post("/organizations/org-1/students/batch", headers=self.platform_headers, json={"prefix": "alpha", "count": 1, "classId": "class-1", "initialPassword": "password123", "initialCredits": 10})
        self.client.post("/organizations/org-2/students/batch", headers=self.platform_headers, json={"prefix": "beta", "count": 1, "classId": "class-9", "initialPassword": "password123", "initialCredits": 10})
        self.client.post("/organizations/org-1/staff", headers=self.platform_headers, json={"username": "org-one-admin", "password": "password123", "role": "organization_admin"})
        self.alpha_headers = self.login("alpha-001")
        self.beta_headers = self.login("beta-001")
        org_admin = self.client.post("/auth/admin/login", json={"username": "org-one-admin", "password": "password123"}).json()
        self.org_admin_headers = {"Authorization": f"Bearer {org_admin['accessToken']}"}
        self.alpha_id = self.user_id(self.alpha_headers)
        self.beta_id = self.user_id(self.beta_headers)

    def login(self, username: str) -> dict[str, str]:
        session = self.client.post("/auth/login", json={"username": username, "password": "password123"}).json()
        return {"Authorization": f"Bearer {session['accessToken']}"}

    def user_id(self, headers: dict[str, str]) -> str:
        return self.client.get("/auth/me", headers=headers).json()["userId"]

    def charge(self, scope_id: str, reservation_id: str, quoted: int = 8, settled: int | None = None) -> UsageEntry:
        self.ledger.reserve("student", scope_id, "credits", quoted, reservation_id=reservation_id)
        self.ledger.finalize_amount(reservation_id, settled)
        entry = next(entry for entry in self.ledger.list_entries(scope="student", scope_id=scope_id) if entry.kind == "charge")
        return entry


def test_usage_entries_endpoint_isolates_organizations(tmp_path) -> None:
    console = CreditConsole(tmp_path)
    console.charge(console.alpha_id, "job-alpha")
    console.charge(console.beta_id, "job-beta")

    own = console.client.get(f"/usage/entries?scope=student&scope_id={console.alpha_id}", headers=console.org_admin_headers)
    foreign = console.client.get(f"/usage/entries?scope=student&scope_id={console.beta_id}", headers=console.org_admin_headers)
    platform_view = console.client.get(f"/usage/entries?scope=student&scope_id={console.beta_id}", headers=console.platform_headers)
    student_view = console.client.get(f"/usage/entries?scope=student&scope_id={console.alpha_id}", headers=console.alpha_headers)

    assert own.status_code == 200
    # Provisioning now writes the initial grant line, so the ledger of a charged
    # student holds both the grant and the settled charge.
    assert {entry["kind"] for entry in own.json()["entries"]} == {"charge", "grant"}
    assert all(entry["scopeId"] == console.alpha_id for entry in own.json()["entries"])
    assert foreign.status_code == 403
    assert platform_view.status_code == 200
    assert {entry["scopeId"] for entry in platform_view.json()["entries"]} == {console.beta_id}
    assert student_view.status_code == 403


def test_usage_entries_endpoint_rejects_organization_scope_of_another_tenant(tmp_path) -> None:
    console = CreditConsole(tmp_path)

    denied = console.client.get("/usage/entries?scope=organization&scope_id=org-2", headers=console.org_admin_headers)
    allowed = console.client.get("/usage/entries?scope=organization", headers=console.org_admin_headers)
    other_class = console.client.get("/usage/entries?scope=class&scope_id=class-9", headers=console.org_admin_headers)
    own_class = console.client.get("/usage/entries?scope=class&scope_id=class-1", headers=console.org_admin_headers)

    assert denied.status_code == 403
    assert allowed.status_code == 200
    assert allowed.json()["scopeId"] == "org-1"
    assert other_class.status_code == 403
    assert own_class.status_code == 200


def test_student_only_sees_their_own_credit_entries(tmp_path) -> None:
    console = CreditConsole(tmp_path)
    console.charge(console.alpha_id, "job-alpha", settled=8)
    console.charge(console.beta_id, "job-beta", settled=8)

    mine = console.client.get("/usage/credits/mine/entries", headers=console.alpha_headers)
    forced = console.client.get(f"/usage/credits/mine/entries?scope_id={console.beta_id}", headers=console.alpha_headers)

    assert mine.status_code == 200
    assert {(entry["scopeId"], entry["kind"], entry["amount"]) for entry in mine.json()["entries"]} == {
        (console.alpha_id, "charge", -8),
        (console.alpha_id, "grant", 10),
    }
    assert forced.json()["entries"] == mine.json()["entries"]
    assert console.client.get("/usage/credits/mine/entries", headers=console.org_admin_headers).status_code == 403


def test_usage_entry_routes_are_append_only() -> None:
    # FastAPI 0.162+ keeps include_router() as lazy _IncludedRouter wrappers in
    # app.routes, so those entries no longer expose .path/.methods. The OpenAPI
    # contract is the version-stable way to inspect the registered operations.
    paths = create_app().openapi()["paths"]
    matched = {path: methods for path, methods in paths.items() if path.startswith("/usage/entries")}

    assert matched, "expected the usage entries routes to be registered"
    for path, methods in matched.items():
        assert not ({"put", "patch", "delete"} & set(methods)), path


def test_refund_endpoint_rejects_non_charge_entries(tmp_path) -> None:
    console = CreditConsole(tmp_path)
    granted = console.client.post(f"/usage/students/{console.alpha_id}/credits", headers=console.org_admin_headers, json={"amount": 5, "note": "补发"})
    assert granted.status_code == 200
    grant_entry = next(entry for entry in console.ledger.list_entries(scope="student", scope_id=console.alpha_id) if entry.kind == "grant" and entry.amount == 5)

    rejected = console.client.post(f"/usage/entries/{grant_entry.entry_id}/refund", headers=console.org_admin_headers, json={"amount": 1, "reason": "误操作"})
    missing = console.client.post("/usage/entries/does-not-exist/refund", headers=console.org_admin_headers, json={"amount": 1, "reason": "误操作"})
    student_attempt = console.client.post(f"/usage/entries/{grant_entry.entry_id}/refund", headers=console.alpha_headers, json={"amount": 1, "reason": "误操作"})

    assert rejected.status_code == 422
    assert missing.status_code == 404
    assert student_attempt.status_code == 403


def test_refund_endpoint_returns_credits_and_is_idempotent(tmp_path) -> None:
    console = CreditConsole(tmp_path)
    charge = console.charge(console.alpha_id, "job-alpha", quoted=8, settled=8)

    first = console.client.post(f"/usage/entries/{charge.entry_id}/refund", headers=console.org_admin_headers, json={"amount": 8, "reason": "服务商失败", "requestId": "refund-alpha-1"})
    second = console.client.post(f"/usage/entries/{charge.entry_id}/refund", headers=console.org_admin_headers, json={"amount": 8, "reason": "服务商失败", "requestId": "refund-alpha-1"})
    after = console.client.get(f"/usage/students/{console.alpha_id}/credits", headers=console.org_admin_headers).json()
    balance = console.client.get("/usage/credits/mine", headers=console.alpha_headers).json()

    assert first.status_code == 200
    assert first.json()["entry"]["kind"] == "refund"
    assert first.json()["entry"]["reference"] == charge.entry_id
    assert first.json()["balance"] == 10
    assert second.status_code == 200
    assert second.json()["entry"]["entryId"] == "refund-alpha-1"
    assert after == {"studentId": console.alpha_id, "granted": 10, "spent": 0, "reserved": 0, "balance": 10}
    assert balance["balance"] == 10
    assert len([entry for entry in console.ledger.list_entries(scope="student", scope_id=console.alpha_id) if entry.kind == "refund"]) == 1


def test_organization_admin_cannot_refund_another_organizations_charge(tmp_path) -> None:
    console = CreditConsole(tmp_path)
    charge = console.charge(console.beta_id, "job-beta", quoted=8, settled=8)

    denied = console.client.post(f"/usage/entries/{charge.entry_id}/refund", headers=console.org_admin_headers, json={"amount": 8, "reason": "越权"})

    assert denied.status_code == 403
    assert console.ledger.committed("student", console.beta_id, "credits") == 8


def test_refund_endpoint_requires_a_reason(tmp_path) -> None:
    console = CreditConsole(tmp_path)
    charge = console.charge(console.alpha_id, "job-alpha", quoted=8, settled=8)

    blank = console.client.post(f"/usage/entries/{charge.entry_id}/refund", headers=console.org_admin_headers, json={"amount": 3, "reason": ""})
    whitespace = console.client.post(f"/usage/entries/{charge.entry_id}/refund", headers=console.org_admin_headers, json={"amount": 3, "reason": "   "})
    omitted = console.client.post(f"/usage/entries/{charge.entry_id}/refund", headers=console.org_admin_headers, json={"amount": 3})

    assert blank.status_code == 422
    assert whitespace.status_code == 422
    assert omitted.status_code == 422
    assert console.ledger.refunded_total(charge.entry_id) == 0
    assert console.ledger.committed("student", console.alpha_id, "credits") == 8

    accepted = console.client.post(f"/usage/entries/{charge.entry_id}/refund", headers=console.org_admin_headers, json={"amount": 3, "reason": "  服务商失败  "})
    assert accepted.status_code == 200
    assert accepted.json()["entry"]["note"] == "服务商失败"


def test_provisioning_records_the_initial_grant_line(tmp_path) -> None:
    console = CreditConsole(tmp_path)
    admin_id = console.user_id(console.platform_headers)

    grants = [entry for entry in entries_of(console.ledger, console.alpha_id) if entry.kind == "grant"]

    assert [(entry.amount, entry.note, entry.actor_id) for entry in grants] == [(10, "初始积分", admin_id)]
    assert console.ledger.summary("student", console.alpha_id) == [{"metric": "credits", "limit": 10, "used": 0, "reserved": 0}]


def seed_legacy_committed(ledger: UsageLedger, scope: str, scope_id: str, metric: str, amount: int) -> None:
    """Simulate rows written before the ledger existed: a total without entries."""
    with ledger._connect() as connection:  # noqa: SLF001 - the gap can only be seeded directly
        connection.execute(
            "insert into usage_committed values (?, ?, ?, ?) on conflict(scope, scope_id, metric) do update set amount = excluded.amount",
            (scope, scope_id, metric, amount),
        )


def test_opening_balance_endpoint_reconciles_a_legacy_total(tmp_path) -> None:
    console = CreditConsole(tmp_path)
    seed_legacy_committed(console.ledger, "student", console.alpha_id, "credits", 30)
    assert console.ledger.ledger_invariant("student", console.alpha_id, "credits") == (30, 0, 30)

    response = console.client.post(
        "/usage/entries/opening-balance",
        headers=console.platform_headers,
        json={"scope": "student", "scopeId": console.alpha_id, "metric": "credits", "note": "上线前账目"},
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["entry"]["kind"], body["entry"]["amount"], body["entry"]["note"]) == ("opening", -30, "上线前账目")
    assert body["previousGap"] == 30
    assert body["openingGap"] == 0
    committed, entries_net, gap = console.ledger.ledger_invariant("student", console.alpha_id, "credits")
    assert (committed, entries_net, gap) == (30, 30, 0)
    assert committed == entries_net + gap
    # The running total is the source of the gap and is never rewritten.
    assert console.ledger.committed("student", console.alpha_id, "credits") == 30


def test_opening_balance_is_not_needed_when_only_charges_and_refunds_exist(tmp_path) -> None:
    console = CreditConsole(tmp_path)
    charge = console.charge(console.alpha_id, "job-alpha", quoted=8, settled=8)
    console.client.post(f"/usage/entries/{charge.entry_id}/refund", headers=console.org_admin_headers, json={"amount": 3, "reason": "部分退回"})

    assert console.ledger.ledger_invariant("student", console.alpha_id, "credits") == (5, 5, 0)
    response = console.client.post(
        "/usage/entries/opening-balance",
        headers=console.platform_headers,
        json={"scope": "student", "scopeId": console.alpha_id},
    )

    assert response.status_code == 409
    assert not [entry for entry in entries_of(console.ledger, console.alpha_id) if entry.kind == "opening"]


def test_opening_balance_requires_platform_admin(tmp_path) -> None:
    console = CreditConsole(tmp_path)
    seed_legacy_committed(console.ledger, "student", console.alpha_id, "credits", 30)

    as_org_admin = console.client.post(
        "/usage/entries/opening-balance",
        headers=console.org_admin_headers,
        json={"scope": "student", "scopeId": console.alpha_id, "metric": "credits"},
    )
    as_student = console.client.post(
        "/usage/entries/opening-balance",
        headers=console.alpha_headers,
        json={"scope": "student", "scopeId": console.alpha_id, "metric": "credits"},
    )

    assert as_org_admin.status_code == 403
    assert as_student.status_code == 403
    assert console.ledger.ledger_invariant("student", console.alpha_id, "credits") == (30, 0, 30)
