from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from apps.api.app.auth.dependencies import require_role, require_session
from apps.api.app.auth.service import AuthService, SessionContext
from apps.api.app.audit.service import AuditLog
from .report import (
    BASIS_CURRENT_CLASS,
    BASIS_MEMBERSHIP,
    BASIS_UNASSIGNED,
    DEFAULT_GROUP_BY,
    REPORT_SCOPES,
    build_credit_report,
    default_period,
    membership_class_at,
    parse_report_date,
    period_bounds,
    utc_window,
)
from .service import UsageEntry, UsageLedger


QUOTA_SCOPES = ("platform", "organization", "class", "student")
ENTRY_PAGE_DEFAULT = 50
ENTRY_PAGE_LIMIT = 200
ENTRY_OFFSET_LIMIT = 10000


class QuotaLimitRequest(BaseModel):
    metric: str = Field(pattern="^(text|image|video|music|storage)$")
    limit: int = Field(ge=0)
    scope: str = Field(default="organization", pattern="^(platform|organization|class|student)$")
    scopeId: str | None = None


class CreditGrantRequest(BaseModel):
    amount: int = Field(gt=0, le=1000000)
    note: str = Field(default="", max_length=200)


class CreditRefundRequest(BaseModel):
    """A refund must always name who is accountable for it."""

    amount: int = Field(gt=0, le=1000000)
    reason: str = Field(min_length=1, max_length=200)
    requestId: str | None = Field(default=None, max_length=120)

    @field_validator("reason")
    @classmethod
    def _require_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("refund reason is required")
        return stripped


class OpeningBalanceRequest(BaseModel):
    """Manual reconciliation of a running total that predates the ledger."""

    scope: str = Field(pattern="^(platform|organization|class|student)$")
    scopeId: str = Field(min_length=1, max_length=120)
    metric: str = Field(default="credits", pattern="^(text|image|video|music|storage|credits)$")
    note: str = Field(default="", max_length=200)


def entry_payload(entry: UsageEntry, refunded: int = 0) -> dict[str, object]:
    return {
        "entryId": entry.entry_id,
        "scope": entry.scope,
        "scopeId": entry.scope_id,
        "metric": entry.metric,
        "amount": entry.amount,
        "kind": entry.kind,
        "reservationId": entry.reservation_id,
        "reference": entry.reference,
        "note": entry.note,
        "actorId": entry.actor_id,
        "createdAt": entry.created_at,
        "refunded": refunded,
    }


def create_usage_router(
    auth_service: AuthService,
    ledger: UsageLedger,
    audit_log: AuditLog | None = None,
    classrooms: object | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/usage", tags=["usage"])
    session_dependency = require_session(auth_service)
    admin_dependency = require_role(session_dependency, "platform_admin", "organization_admin")
    platform_dependency = require_role(session_dependency, "platform_admin")

    def assert_scope_access(session: SessionContext, scope: str, scope_id: str) -> None:
        """Reject queries that reach outside the caller's organization.

        The query string is never trusted: for ``class`` and ``student`` scopes the
        owner is resolved from the account store, not from the request.
        """
        if session.role == "platform_admin":
            return
        if scope == "organization" and scope_id == session.organization_id:
            return
        if scope == "class" and scope_id and auth_service.users_for_organization(session.organization_id, class_id=scope_id, limit=1):
            return
        if scope == "student" and scope_id:
            student = auth_service.user_for_id(scope_id)
            if student is not None and student.role == "student" and student.organization_id == session.organization_id:
                return
        raise HTTPException(status_code=403, detail="organization access denied")

    def credit_record(scope: str, scope_id: str) -> dict[str, int]:
        record = next((item for item in ledger.summary(scope, scope_id) if item["metric"] == "credits"), None)
        granted = int(record["limit"]) if record else 0
        spent = int(record["used"]) if record else 0
        reserved = int(record["reserved"]) if record else 0
        return {"granted": granted, "spent": spent, "reserved": reserved, "balance": max(0, granted - spent - reserved)}

    def page_size(limit: int) -> int:
        return max(1, min(int(limit), ENTRY_PAGE_LIMIT))

    def page_offset(offset: int) -> int:
        return max(0, min(int(offset), ENTRY_OFFSET_LIMIT))

    def resolve_scope_id(underscore: str | None, camel: str | None) -> str | None:
        """Accept both ``scope_id`` and ``scopeId`` without guessing between them.

        Every response body is camelCase, so a caller echoing that spelling must
        not be silently ignored — being ignored used to turn "this student's
        ledger" into the organization's empty ledger with a 200. Two different
        values are therefore a request error: picking one would answer about a
        different owner than the caller asked for.
        """
        snake = (underscore or "").strip()
        humped = (camel or "").strip()
        if snake and humped and snake != humped:
            raise HTTPException(status_code=422, detail="scopeId 与 scope_id 冲突，请只提供其中一个")
        return snake or humped or None

    def path_scope_id(scope: str, resolved: str | None, session: SessionContext) -> str:
        """Resolve the owner a query reads, refusing to widen a student/class read.

        ``scope=student`` without an id used to fall back to the caller's
        organization, which answers a question nobody asked — and answers it with
        an empty table, indistinguishable from "this student spent nothing".
        """
        if resolved:
            return resolved
        if scope in ("student", "class"):
            raise HTTPException(status_code=422, detail=f"scope={scope} 需要 scopeId（或 scope_id）")
        if scope == "organization":
            return session.organization_id
        return ""

    def bounded_period(since: str | None, until: str | None) -> tuple[str | None, str | None, str | None]:
        """``period_bounds`` with the HTTP shape of its failure.

        The Beijing-day conversion lives in ``report`` so the ledger table and the
        cost report cannot drift apart by eight hours; only the 422 mapping stays
        here, because "invalid date" is a request error rather than a domain one.
        """
        try:
            return period_bounds(since, until)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=f"invalid date: {error}") from error

    @router.get("/summary")
    def summary(
        scope: str = "organization",
        scope_id: str | None = Query(default=None),
        scope_id_camel: str | None = Query(default=None, alias="scopeId"),
        session: SessionContext = Depends(admin_dependency),
    ) -> dict[str, object]:
        if scope not in QUOTA_SCOPES:
            raise HTTPException(status_code=422, detail="unsupported quota scope")
        resolved = resolve_scope_id(scope_id, scope_id_camel)
        effective_scope_id = path_scope_id(scope, resolved, session) or session.organization_id
        if session.role != "platform_admin" and (scope != "organization" or effective_scope_id != session.organization_id):
            raise HTTPException(status_code=403, detail="organization access denied")
        return {"scope": scope, "scopeId": effective_scope_id, "metrics": ledger.summary(scope, effective_scope_id)}

    @router.get("/mine")
    def my_summary(session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        """Expose only the effective creation allowance to the signed-in learner."""
        user = auth_service.user_for_id(session.user_id)
        scopes = [("student", session.user_id)]
        if user and user.class_id:
            scopes.append(("class", user.class_id))
        scopes.append(("organization", session.organization_id))
        metrics = []
        for metric in ("text", "image", "music", "video"):
            selected = ledger.configured_scope(scopes, metric)
            if selected is None:
                continue
            record = next((item for item in ledger.summary(*selected) if item["metric"] == metric), None)
            if record:
                metrics.append({**record, "scope": selected[0], "scopeId": selected[1], "remaining": max(0, int(record["limit"]) - int(record["used"]) - int(record["reserved"]))})
        return {"metrics": metrics}

    @router.get("/credits/mine")
    def my_credits(session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        configured = ledger.is_configured("student", session.user_id, "credits") if session.role == "student" else False
        if not configured:
            return {"configured": False, "granted": 0, "spent": 0, "reserved": 0, "balance": 0}
        return {"configured": True, **credit_record("student", session.user_id)}

    @router.get("/credits/mine/entries")
    def my_credit_entries(
        limit: int = 10,
        since: str | None = None,
        until: str | None = None,
        offset: int = 0,
        session: SessionContext = Depends(session_dependency),
    ) -> dict[str, object]:
        """The learner's own ledger lines; the scope owner is always the session user."""
        if session.role != "student":
            raise HTTPException(status_code=403, detail="student credits are only visible to the student")
        since_bound, until_bound, before_bound = bounded_period(since, until)
        entries = ledger.list_entries(
            scope="student",
            scope_id=session.user_id,
            metric="credits",
            limit=page_size(limit),
            since=since_bound,
            until=until_bound,
            before=before_bound,
            offset=page_offset(offset),
        )
        return {"entries": [entry_payload(entry, ledger.refunded_total(entry.entry_id) if entry.kind == "charge" else 0) for entry in entries]}

    @router.get("/entries")
    def list_entries(
        scope: str = "student",
        scope_id: str | None = Query(default=None),
        scope_id_camel: str | None = Query(default=None, alias="scopeId"),
        metric: str = "credits",
        limit: int = ENTRY_PAGE_DEFAULT,
        since: str | None = None,
        until: str | None = None,
        offset: int = 0,
        session: SessionContext = Depends(admin_dependency),
    ) -> dict[str, object]:
        if scope not in QUOTA_SCOPES:
            raise HTTPException(status_code=422, detail="unsupported quota scope")
        effective_scope_id = path_scope_id(scope, resolve_scope_id(scope_id, scope_id_camel), session)
        if not effective_scope_id:
            raise HTTPException(status_code=422, detail="scopeId（或 scope_id）is required")
        assert_scope_access(session, scope, effective_scope_id)
        since_bound, until_bound, before_bound = bounded_period(since, until)
        entries = ledger.list_entries(
            scope=scope,
            scope_id=effective_scope_id,
            metric=metric or None,
            limit=page_size(limit),
            since=since_bound,
            until=until_bound,
            before=before_bound,
            offset=page_offset(offset),
        )
        return {
            "scope": scope,
            "scopeId": effective_scope_id,
            "metric": metric,
            "entries": [entry_payload(entry, ledger.refunded_total(entry.entry_id) if entry.kind == "charge" else 0) for entry in entries],
        }

    def _classroom(class_id: str) -> object | None:
        return (getattr(classrooms, "classrooms", {}) or {}).get(class_id)

    def _memberships() -> list[object]:
        return list(getattr(classrooms, "memberships", []) or [])

    def assert_report_access(session: SessionContext, scope: str, scope_id: str) -> None:
        """A report may only reach inside the caller's own organization.

        An out-of-tenant target is a permission error, never an empty table:
        silently returning zero rows would look like "this class spent nothing".
        """
        if session.role == "platform_admin":
            return
        if scope == "organization":
            assert_scope_access(session, "organization", scope_id)
            return
        if scope == "class":
            classroom = _classroom(scope_id)
            if classroom is not None and getattr(classroom, "organization_id", None) == session.organization_id:
                return
            if classroom is None:
                assert_scope_access(session, "class", scope_id)
                return
            raise HTTPException(status_code=403, detail="organization access denied")
        if scope == "student":
            student = auth_service.user_for_id(scope_id)
            if student is not None and student.role == "student" and student.organization_id == session.organization_id:
                return
            raise HTTPException(status_code=403, detail="organization access denied")
        raise HTTPException(status_code=422, detail="unsupported report scope")

    @router.get("/report")
    def usage_report(
        scope: str = "organization",
        scope_id: str | None = Query(default=None),
        scope_id_camel: str | None = Query(default=None, alias="scopeId"),
        groupBy: str | None = None,
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = None,
        session: SessionContext = Depends(admin_dependency),
    ) -> dict[str, object]:
        """Credit spend attributed to organization, class or student for a period.

        Only ``metric='credits'`` is counted; the capability meters share this
        table but are a different currency and would double the totals.
        """
        if scope not in REPORT_SCOPES:
            raise HTTPException(status_code=422, detail="unsupported report scope")
        group_by = groupBy or DEFAULT_GROUP_BY[scope]
        if group_by not in ("class", "student"):
            raise HTTPException(status_code=422, detail="unsupported groupBy")
        if scope == "student":
            group_by = "student"
        # Same owner contract as /summary and /entries: both spellings are read,
        # two different values are a 422, and a student/class read never falls
        # back to the organization. organization keeps its session default.
        target_id = path_scope_id(scope, resolve_scope_id(scope_id, scope_id_camel), session).strip()
        if not target_id:
            raise HTTPException(status_code=422, detail="scopeId is required")
        assert_report_access(session, scope, target_id)

        try:
            start, end = default_period()
            start = parse_report_date(from_, start)
            end = parse_report_date(to, end)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        if start > end:
            raise HTTPException(status_code=422, detail="from must not be after to")
        since_utc, before_utc = utc_window(start, end)

        if scope == "class":
            classroom = _classroom(target_id)
            if classroom is not None:
                organization_id = getattr(classroom, "organization_id", "") or ""
            elif session.role != "platform_admin":
                # The class is missing from this process's registry (another API
                # instance may have created it, or the manager is not wired). The
                # caller is still pinned to its own organization, so that is the
                # only tenant this report may read — never "everyone who shares
                # this class id".
                organization_id = session.organization_id
            else:
                organization_id = ""
        elif scope == "student":
            student = auth_service.user_for_id(target_id)
            organization_id = student.organization_id if student is not None else ""
        else:
            organization_id = target_id

        organization_users = auth_service.users_for_organization(organization_id, role="student") if organization_id else []
        names = {user.user_id: username for username, user in organization_users}
        current_class = {user.user_id: user.class_id for _, user in organization_users}
        memberships = _memberships()
        if scope == "student":
            student_ids = {target_id}
        elif scope == "class":
            student_ids = {student_id for student_id, class_id in current_class.items() if class_id == target_id}
            for record in memberships:
                if getattr(record, "class_id", None) != target_id:
                    continue
                # Membership rows carry their own organization: without this the
                # same class id in two tenants would mix students together.
                if organization_id and getattr(record, "organization_id", None) != organization_id:
                    continue
                student_ids.add(getattr(record, "student_id", ""))
            if organization_id:
                student_ids &= set(names)
        else:
            student_ids = set(names)

        def class_for(student_id: str, created_at: str) -> tuple[str | None, str]:
            # Time travel first: the class the student sat in when the entry was
            # written. Only when history is missing do we fall back to today's
            # class — and the row says so, because a guessed class must never be
            # indistinguishable from a recorded one.
            class_id = membership_class_at(memberships, student_id, created_at)
            if class_id:
                return class_id, BASIS_MEMBERSHIP
            current = current_class.get(student_id)
            if current:
                return current, BASIS_CURRENT_CLASS
            return None, BASIS_UNASSIGNED

        entries = [
            entry
            for entry in ledger.entries_in_period(metric="credits", kinds=("charge", "refund"), since=since_utc, before=before_utc)
            if entry.scope == "student" and entry.scope_id in student_ids
        ]
        report = build_credit_report(
            entries=entries,
            scope=scope,
            scope_id=target_id,
            group_by=group_by,
            class_for=class_for,
            name_for=lambda student_id: names.get(student_id, student_id),
        )
        return {
            "scope": scope,
            "scopeId": target_id,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "unit": "credits",
            "total": report["total"],
            "rows": report["rows"],
        }

    @router.post("/entries/opening-balance")
    def balance_opening(request: OpeningBalanceRequest, session: SessionContext = Depends(platform_dependency)) -> dict[str, object]:
        """Write the single ``opening`` line that closes a scope's ledger gap.

        Rewriting historical totals automatically at start-up would silently
        mutate production books, so the gap is reconciled once, on purpose, by a
        platform administrator. The written line is ``amount = -gap`` so the
        invariant ``committed == entries_net`` holds afterwards.
        """
        committed, entries_net, gap = ledger.ledger_invariant(request.scope, request.scopeId, request.metric)
        if gap == 0:
            raise HTTPException(status_code=409, detail="无需结转：账目与流水已经一致")
        note = request.note.strip() or "期初结转"
        entry = ledger.write_opening_balance(request.scope, request.scopeId, request.metric, -gap, actor_id=session.user_id, note=note)
        if audit_log:
            audit_log.record(
                organization_id=session.organization_id,
                actor_id=session.user_id,
                action="credits.opening_balanced",
                target_type="quota",
                target_id=f"{request.scope}:{request.scopeId}:{request.metric}",
            )
        settled_committed, settled_net, settled_gap = ledger.ledger_invariant(request.scope, request.scopeId, request.metric)
        if settled_gap != 0:
            raise HTTPException(status_code=500, detail="期初结转流水已写入，但账目仍然不一致，请人工核对")
        return {
            "entry": entry_payload(entry),
            "scope": request.scope,
            "scopeId": request.scopeId,
            "metric": request.metric,
            "previousGap": gap,
            "committed": settled_committed,
            "entriesNet": settled_net,
            "openingGap": settled_gap,
            "before": {"committed": committed, "entriesNet": entries_net},
        }

    @router.post("/admin/backfill-initial-grants")
    def backfill_initial_grants(session: SessionContext = Depends(platform_dependency)) -> dict[str, int]:
        """Backfill the initial-grant audit line for legacy students.

        Storefront students created before the ledger started recording the
        initial allowance carry a ``usage_limits`` row — the allowance already
        issued — but no ``usage_entries`` line, so the "issued" total is
        unreconciled. This walks every student and, for each one that is
        configured with a positive credits allowance but has no entry yet, writes
        a single ``kind="grant"`` line equal to their current limit.

        The allowance itself is never touched — ``record_initial_grant`` only
        appends the audit line and never accumulates, so a student that already
        has an entry is skipped by its own dedup guard and nothing is ever
        double-counted. The run is manual by design: it is a platform-admin
        action and is deliberately not wired to API start-up, so production books
        are never mutated automatically.
        """
        created = 0
        skipped = 0
        for student_id in auth_service.student_user_ids():
            if not ledger.is_configured("student", student_id, "credits"):
                # Not yet given an allowance; nothing to record.
                skipped += 1
                continue
            credits = next((item for item in ledger.summary("student", student_id) if item["metric"] == "credits"), None)
            limit_value = int(credits["limit"]) if credits else 0
            if limit_value <= 0:
                # A zero allowance means there is nothing to issue.
                skipped += 1
                continue
            entry = ledger.record_initial_grant("student", student_id, "credits", limit_value, actor_id=session.user_id)
            if entry is None:
                # Already has an entry; the dedup guard skipped it.
                skipped += 1
            else:
                created += 1
        if audit_log:
            audit_log.record(
                organization_id=session.organization_id,
                actor_id=session.user_id,
                action="credits.initial_grants_backfilled",
                target_type="platform",
                target_id="students",
            )
        return {"created": created, "skipped": skipped}

    @router.post("/entries/{entry_id}/refund")
    def refund_entry(entry_id: str, request: CreditRefundRequest, session: SessionContext = Depends(admin_dependency)) -> dict[str, object]:
        """Compensate one settled charge; the reason is required by the schema."""
        original = ledger.entry_for_id(entry_id)
        if original is None:
            raise HTTPException(status_code=404, detail="usage entry not found")
        assert_scope_access(session, original.scope, original.scope_id)
        if original.kind != "charge":
            raise HTTPException(status_code=422, detail="only charge entries can be refunded")
        try:
            entry = ledger.refund(entry_id, request.amount, reason=request.reason, actor_id=session.user_id, request_id=(request.requestId or "").strip())
        except KeyError as error:
            raise HTTPException(status_code=404, detail="usage entry not found") from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="credits.refunded", target_type="student", target_id=original.scope_id)
        record = credit_record(original.scope, original.scope_id)
        return {"entry": entry_payload(entry), "scope": original.scope, "scopeId": original.scope_id, **record}

    @router.post("/students/{student_id}/credits")
    def grant_credits(student_id: str, request: CreditGrantRequest, session: SessionContext = Depends(admin_dependency)) -> dict[str, object]:
        student = auth_service.user_for_id(student_id)
        if student is None or student.role != "student" or (session.role != "platform_admin" and student.organization_id != session.organization_id):
            raise HTTPException(status_code=404, detail="student not found")
        ledger.grant("student", student_id, "credits", request.amount, actor_id=session.user_id, note=request.note)
        if audit_log:
            audit_log.record(organization_id=student.organization_id, actor_id=session.user_id, action="credits.granted", target_type="student", target_id=student_id)
        record = credit_record("student", student_id)
        return {"studentId": student_id, "granted": record["granted"], "balance": record["balance"]}

    @router.get("/students/{student_id}/credits")
    def student_credit_detail(student_id: str, session: SessionContext = Depends(admin_dependency)) -> dict[str, object]:
        student = auth_service.user_for_id(student_id)
        if student is None or student.role != "student" or (session.role != "platform_admin" and student.organization_id != session.organization_id):
            raise HTTPException(status_code=404, detail="student not found")
        return {"studentId": student_id, **credit_record("student", student_id)}

    @router.post("/limits")
    def set_limit(request: QuotaLimitRequest, session: SessionContext = Depends(admin_dependency)) -> dict[str, object]:
        scope_id = request.scopeId or session.organization_id
        if session.role != "platform_admin" and (request.scope != "organization" or scope_id != session.organization_id):
            raise HTTPException(status_code=403, detail="organization access denied")
        ledger.set_limit(request.scope, scope_id, request.metric, request.limit)
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="quota.limit_changed", target_type="quota", target_id=f"{request.scope}:{scope_id}:{request.metric}")
        return {"scope": request.scope, "scopeId": scope_id, "metric": request.metric, "limit": request.limit}

    return router
