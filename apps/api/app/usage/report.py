"""Credit cost attribution: organization → class → student, over a period.

The rules here are deliberately explicit and narrow:

* only ``metric='credits'`` counts — the capability meters (text/image/… ) also
  live in this table and mixing them in would double the money;
* ``charged`` is ``SUM(-amount)`` of ``charge`` lines because a charge is stored
  as a negative amount; ``refunded`` is ``SUM(amount)`` of ``refund`` lines and
  ``net = charged - refunded``;
* a refund is booked on the day the refund happened, never back onto the
  original charge's period — a period that was already reported must not
  silently change afterwards;
* a class is resolved from the student's membership *at the moment of the
  entry*, so a transfer does not drag old charges into the new class.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from .service import UsageEntry

UNASSIGNED_KEY = "unassigned"
UNASSIGNED_NAME = "未分班"
# How a row's class was determined, weakest first. A report is only as precise
# as its weakest line, so rows carry the minimum rank of the lines they contain.
BASIS_UNASSIGNED = "unassigned"
BASIS_CURRENT_CLASS = "current_class"
BASIS_MEMBERSHIP = "membership"
BASIS_BY_RANK = {0: BASIS_UNASSIGNED, 1: BASIS_CURRENT_CLASS, 2: BASIS_MEMBERSHIP}
BASIS_RANK = {basis: rank for rank, basis in BASIS_BY_RANK.items()}
REPORT_SCOPES = ("organization", "class", "student")
DEFAULT_GROUP_BY = {"organization": "class", "class": "student", "student": "student"}
# The report answers "what happened on this school day", and a school day is a
# Beijing calendar day. Ledger timestamps stay UTC; only the window is converted.
CST = timezone(timedelta(hours=8))


def parse_report_date(value: str | None, fallback: date) -> date:
    """Accept ``YYYY-MM-DD`` only; the report is a calendar-day report."""
    if not value:
        return fallback
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"invalid date: {value}") from error


def default_period(today: date | None = None) -> tuple[date, date]:
    """Current month so far, in Beijing days — the window administrators ask for."""
    current = today or datetime.now(CST).date()
    return current.replace(day=1), current


def utc_window(start: date, end: date) -> tuple[str, str]:
    """Beijing calendar days ``[start, end]`` → UTC ``[since, before)`` strings.

    Converting here rather than in SQL (``datetime(created_at, '+8 hours')``)
    keeps the ``created_at`` index usable: the query stays a plain text range.
    """
    since = datetime.combine(start, time.min, tzinfo=CST).astimezone(timezone.utc)
    before = datetime.combine(end + timedelta(days=1), time.min, tzinfo=CST).astimezone(timezone.utc)
    return since.strftime("%Y-%m-%dT%H:%M:%S"), before.strftime("%Y-%m-%dT%H:%M:%S")


def period_bounds(since: str | None, until: str | None) -> tuple[str | None, str | None, str | None]:
    """Normalise raw ``since``/``until`` filters into ``(since, until, before)``.

    A bare ``YYYY-MM-DD`` means a Beijing calendar day (converted to UTC here, so
    both the ledger table and the cost report agree on what "a day" is); a full
    timestamp passes through untouched for audit callers.

    The second and third results are **never both set** — ``entry_filters``
    raises when it receives both, so returning an inclusive and an exclusive
    upper bound at the same time would turn every dated request into a 422.
    """
    start_bound, end_bound, upper_bound = since, until, None
    if since and len(since) == 10:
        start_bound = utc_window(date.fromisoformat(since), date.fromisoformat(since))[0]
    if until and len(until) == 10:
        end_bound = None
        upper_bound = utc_window(date.fromisoformat(until), date.fromisoformat(until))[1]
    return start_bound, end_bound, upper_bound


def entry_moment(created_at: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(created_at)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def membership_class_at(
    memberships: Iterable[object],
    student_id: str,
    created_at: str,
) -> str | None:
    """The class the student sat in when the entry was written.

    ``joined_at <= moment AND (left_at IS NULL OR left_at > moment)`` mirrors a
    half-open interval: an entry written at the exact instant of the transfer
    belongs to the new class, and a gap between two records yields ``None`` so
    the caller can fall back instead of guessing.
    """
    moment = entry_moment(created_at)
    if moment is None:
        return None
    for record in memberships:
        if getattr(record, "student_id", None) != student_id:
            continue
        joined_at = getattr(record, "joined_at", None)
        left_at = getattr(record, "left_at", None)
        if joined_at is None or joined_at > moment:
            continue
        if left_at is not None and left_at <= moment:
            continue
        return getattr(record, "class_id", None)
    return None


@dataclass
class _Bucket:
    key: str
    name: str
    students: set[str] = field(default_factory=set)
    charged: int = 0
    refunded: int = 0
    basis_rank: int = BASIS_RANK[BASIS_MEMBERSHIP]

    @property
    def basis(self) -> str:
        return BASIS_BY_RANK[self.basis_rank]


def build_credit_report(
    *,
    entries: Sequence[UsageEntry],
    scope: str,
    scope_id: str,
    group_by: str,
    class_for: Callable[[str, str], tuple[str | None, str]],
    name_for: Callable[[str], str],
) -> dict[str, object]:
    """Aggregate filtered credit lines into attribution rows.

    ``entries`` must already be limited to one tenant and one period; this
    function only does the money math and the attribution. ``class_for`` returns
    the class *and* how it was determined in a single pass, so a row can never
    claim a precise attribution it did not have.

    ``basis`` describes how the *class* was determined, and that holds for student
    rows too: it says "this is where the student sat", not anything about the
    student's own identity.
    """
    buckets: dict[str, _Bucket] = {}

    def bucket(key: str, name: str) -> _Bucket:
        current = buckets.get(key)
        if current is None:
            current = _Bucket(key=key, name=name)
            buckets[key] = current
        return current

    for entry in entries:
        if scope == "student" and entry.scope_id != scope_id:
            continue
        class_id, basis = class_for(entry.scope_id, entry.created_at)
        if group_by == "class":
            if scope == "class" and class_id != scope_id:
                continue
            row = bucket(class_id or UNASSIGNED_KEY, class_id or UNASSIGNED_NAME)
        else:
            if scope == "class" and class_id != scope_id:
                continue
            row = bucket(entry.scope_id, name_for(entry.scope_id))
        row.students.add(entry.scope_id)
        # A row is only as trustworthy as its weakest line: never let a guessed
        # class hide behind a precisely attributed one.
        row.basis_rank = min(row.basis_rank, BASIS_RANK[basis])
        if entry.kind == "charge":
            row.charged += -entry.amount
        elif entry.kind == "refund":
            row.refunded += entry.amount

    rows = [
        {
            "key": item.key,
            "name": item.name,
            "count": len(item.students),
            "charged": item.charged,
            "refunded": item.refunded,
            "net": item.charged - item.refunded,
            "basis": item.basis,
        }
        for item in buckets.values()
    ]
    rows.sort(key=lambda row: (-int(row["charged"]), str(row["key"])))
    return {
        "total": {
            "charged": sum(int(row["charged"]) for row in rows),
            "refunded": sum(int(row["refunded"]) for row in rows),
            "net": sum(int(row["net"]) for row in rows),
        },
        "rows": rows,
    }
