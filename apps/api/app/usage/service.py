from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Literal
import logging
import sqlite3
import uuid


logger = logging.getLogger("usage.reservations")


class QuotaExceeded(PermissionError):
    pass


@dataclass(frozen=True)
class Reservation:
    """One live hold on a quota, written before work starts and settled after it.

    ``created_at`` exists **for after-the-fact diagnosis only** (how long a hold
    has been sitting there); the sweep deliberately does *not* read it, and an
    empty value — every row migrated from a database that predates the column —
    is therefore harmless. Do not wire it into any expiry rule: a hold's legal
    lifetime is queue wait plus every retry, so any timestamp threshold kills
    reservations that are still doing real work.
    """

    scope: str
    scope_id: str
    metric: str
    amount: int
    # Added last with a default on purpose: rows written before the column
    # existed must still load, and every existing ``Reservation(...)`` call site
    # keeps working unchanged.
    created_at: str = ""


@dataclass(frozen=True)
class UsageEntry:
    """One immutable line of the credit ledger.

    A positive ``amount`` moves credits into the scope (grant) or back to it
    (refund); a negative ``amount`` is a settled charge. ``opening`` lines are
    negative one-off adjustments written by the reconciliation endpoint when a
    running total predates the ledger. Entries are append-only: there is
    intentionally no update or delete path anywhere in the codebase.
    """

    entry_id: str
    scope: str
    scope_id: str
    metric: str
    amount: int
    kind: str
    reservation_id: str = ""
    reference: str = ""
    note: str = ""
    actor_id: str = ""
    created_at: str = ""


ENTRY_COLUMNS = "entry_id, scope, scope_id, metric, amount, kind, reservation_id, reference, note, actor_id, created_at"
RESERVATION_COLUMNS = "reservation_id, scope, scope_id, metric, amount, created_at"
RESERVATION_FIELDS = "scope, scope_id, metric, amount, created_at"
ENTRY_KINDS = ("grant", "charge", "refund", "opening", "release")
OPENING_KINDS = ("charge", "refund", "opening")

# What the job owner (the media module) reports back about the task behind one
# reservation. ``no_job`` means "this id is not mine" — the ledger never parses
# ids to guess, so a naming change in media cannot silently disable the sweep.
JobVerdict = Literal["succeeded", "failed", "missing", "live", "no_job"]


def entry_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def next_day(value: str) -> str:
    """The exclusive upper bound that covers the whole ``YYYY-MM-DD`` day."""
    return (date.fromisoformat(value) + timedelta(days=1)).isoformat()


def within_period(created_at: str, since: str | None = None, until: str | None = None) -> bool:
    """Text comparison on ISO timestamps; ``until`` is an inclusive right edge.

    A date-only ``until`` covers the whole day, so it is compared against the
    next midnight with a strict ``<``. Timestamps are stored as UTC ISO strings,
    which keeps plain lexicographic ordering correct.
    """
    if since and created_at < since:
        return False
    if until:
        if len(until) == 10:
            return created_at < next_day(until)
        return created_at <= until
    return True


def entry_filters(
    *,
    scope: str | None = None,
    scope_id: str | None = None,
    metric: str | None = None,
    kinds: tuple[str, ...] | None = None,
    since: str | None = None,
    until: str | None = None,
    before: str | None = None,
    placeholder: str = "?",
) -> tuple[str, list[str]]:
    """Build the shared ``WHERE`` clause for both ledger backends.

    The SQLite and Postgres ledgers must filter identically — a copy that drifts
    is exactly how "PG silently returns an empty report" bugs are born. Callers
    only choose the placeholder style (``?`` vs ``%s``).

    ``until`` is inclusive (a date-only value covers the whole day); ``before``
    is exclusive and always a full timestamp. They are mutually exclusive; passing
    both used to narrow the window silently (``<= until and < before``), which
    reads like an empty result rather than a bug.
    """
    if until and before:
        raise ValueError("entry_filters takes either until (inclusive) or before (exclusive), not both")
    clauses: list[str] = []
    params: list[str] = []
    if scope:
        clauses.append(f"scope = {placeholder}")
        params.append(scope)
    if scope_id:
        clauses.append(f"scope_id = {placeholder}")
        params.append(scope_id)
    if metric:
        clauses.append(f"metric = {placeholder}")
        params.append(metric)
    if kinds:
        clauses.append(f"kind in ({', '.join(placeholder for _ in kinds)})")
        params.extend(kinds)
    if since:
        clauses.append(f"created_at >= {placeholder}")
        params.append(since)
    if until:
        if len(until) == 10:
            clauses.append(f"created_at < {placeholder}")
            params.append(next_day(until))
        else:
            clauses.append(f"created_at <= {placeholder}")
            params.append(until)
    if before:
        clauses.append(f"created_at < {placeholder}")
        params.append(before)
    return (f" where {' and '.join(clauses)}" if clauses else ""), params


def _row_to_entry(row: tuple[object, ...]) -> UsageEntry:
    return UsageEntry(
        entry_id=str(row[0]),
        scope=str(row[1]),
        scope_id=str(row[2]),
        metric=str(row[3]),
        amount=int(row[4]),
        kind=str(row[5]),
        reservation_id=str(row[6] or ""),
        reference=str(row[7] or ""),
        note=str(row[8] or ""),
        actor_id=str(row[9] or ""),
        created_at=str(row[10] or ""),
    )


def _row_to_reservation(row: tuple[object, ...]) -> Reservation:
    """Map ``(scope, scope_id, metric, amount, created_at)`` to a Reservation."""
    return Reservation(
        scope=str(row[0]),
        scope_id=str(row[1]),
        metric=str(row[2]),
        amount=int(row[3]),
        created_at=str(row[4] or ""),
    )


class UsageLedger:
    def __init__(self, limits: dict[tuple[str, str, str], int], storage_path: str | Path | None = None) -> None:
        self._limits = limits
        self._committed: dict[tuple[str, str, str], int] = {}
        self._reserved: dict[tuple[str, str, str], int] = {}
        self._reservations: dict[str, Reservation] = {}
        self._entries: list[UsageEntry] = []
        self._storage_path = Path(storage_path) if storage_path else None
        if self._storage_path:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize_storage()
            self._load_storage()

    def _connect(self) -> sqlite3.Connection:
        if not self._storage_path:
            raise RuntimeError("usage persistence is not configured")
        return sqlite3.connect(self._storage_path)

    def _initialize_storage(self) -> None:
        with self._connect() as connection:
            connection.execute("create table if not exists usage_limits (scope text, scope_id text, metric text, amount integer not null, primary key (scope, scope_id, metric))")
            connection.execute("create table if not exists usage_committed (scope text, scope_id text, metric text, amount integer not null, primary key (scope, scope_id, metric))")
            connection.execute("create table if not exists usage_reservations (reservation_id text primary key, scope text not null, scope_id text not null, metric text not null, amount integer not null, created_at text not null default '')")
            connection.execute("create table if not exists usage_entries (entry_id text primary key, scope text not null, scope_id text not null, metric text not null, amount integer not null, kind text not null, reservation_id text not null default '', reference text not null default '', note text not null default '', actor_id text not null default '', created_at text not null)")
            connection.execute("create index if not exists usage_entries_scope on usage_entries(scope, scope_id, metric)")
            connection.execute("create index if not exists usage_entries_reference on usage_entries(reference)")
            connection.execute("create index if not exists usage_entries_created_at on usage_entries(created_at)")
            # ``create table if not exists`` never adds a column to an existing
            # table, so old databases get the timestamp through an explicit
            # alter. Rows that predate it keep an empty string, which is why the
            # sweep must never depend on ``created_at`` to decide anything.
            reservation_columns = {row[1] for row in connection.execute("pragma table_info(usage_reservations)").fetchall()}
            if "created_at" not in reservation_columns:
                connection.execute("alter table usage_reservations add column created_at text not null default ''")

    def _load_storage(self) -> None:
        with self._connect() as connection:
            for scope, scope_id, metric, amount in connection.execute("select scope, scope_id, metric, amount from usage_limits"):
                self._limits[(scope, scope_id, metric)] = amount
            for scope, scope_id, metric, amount in connection.execute("select scope, scope_id, metric, amount from usage_committed"):
                self._committed[(scope, scope_id, metric)] = amount
            for row in connection.execute(f"select {RESERVATION_COLUMNS} from usage_reservations"):
                reservation = _row_to_reservation(row[1:])
                self._reservations[str(row[0])] = reservation
                key = (reservation.scope, reservation.scope_id, reservation.metric)
                self._reserved[key] = self._reserved.get(key, 0) + reservation.amount
            self._entries = [_row_to_entry(row) for row in connection.execute(f"select {ENTRY_COLUMNS} from usage_entries order by created_at, rowid")]

    def _persist_limit(self, key: tuple[str, str, str]) -> None:
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("insert into usage_limits values (?, ?, ?, ?) on conflict(scope, scope_id, metric) do update set amount=excluded.amount", (*key, self._limits[key]))

    def _persist_committed(self, key: tuple[str, str, str]) -> None:
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("insert into usage_committed values (?, ?, ?, ?) on conflict(scope, scope_id, metric) do update set amount=excluded.amount", (*key, self._committed.get(key, 0)))

    @staticmethod
    def _write_entry(connection: sqlite3.Connection, entry: UsageEntry) -> None:
        """Append one ledger line on the caller's connection so it shares the transaction."""
        connection.execute(
            "insert into usage_entries values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entry.entry_id,
                entry.scope,
                entry.scope_id,
                entry.metric,
                entry.amount,
                entry.kind,
                entry.reservation_id,
                entry.reference,
                entry.note,
                entry.actor_id,
                entry.created_at,
            ),
        )

    def set_limit(self, scope: str, scope_id: str, metric: str, amount: int) -> None:
        if amount < 0:
            raise ValueError("limit cannot be negative")
        key = (scope, scope_id, metric)
        self._limits[key] = amount
        self._persist_limit(key)

    def grant(self, scope: str, scope_id: str, metric: str, amount: int, *, actor_id: str = "", note: str = "") -> UsageEntry:
        if amount <= 0:
            raise ValueError("grant must be positive")
        key = (scope, scope_id, metric)
        entry = UsageEntry(
            entry_id=f"grant-{uuid.uuid4().hex[:12]}",
            scope=scope,
            scope_id=scope_id,
            metric=metric,
            amount=amount,
            kind="grant",
            note=note,
            actor_id=actor_id,
            created_at=entry_timestamp(),
        )
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("begin immediate")
                connection.execute("insert into usage_limits values (?, ?, ?, ?) on conflict(scope, scope_id, metric) do update set amount = usage_limits.amount + excluded.amount", (*key, amount))
                self._write_entry(connection, entry)
            return entry
        self._limits[key] = self._limits.get(key, 0) + amount
        self._entries.append(entry)
        return entry

    def record_initial_grant(self, scope: str, scope_id: str, metric: str, amount: int, *, actor_id: str = "", note: str = "初始积分") -> UsageEntry | None:
        """Append the audit line for an initial allowance without touching the limit.

        ``set_limit`` overwrites the allowance, so it cannot be promoted to
        ``grant`` (which accumulates). This helper therefore only writes the
        ``kind="grant"`` line and leaves ``usage_limits`` exactly as the caller
        set it. It is a no-op for an owner that already has any entry on that
        metric, so editing the initial allowance again never inflates the ledger.
        """
        if amount <= 0:
            return None
        entry = UsageEntry(
            entry_id=f"grant-{uuid.uuid4().hex[:12]}",
            scope=scope,
            scope_id=scope_id,
            metric=metric,
            amount=amount,
            kind="grant",
            note=note,
            actor_id=actor_id,
            created_at=entry_timestamp(),
        )
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("begin immediate")
                existing = connection.execute("select 1 from usage_entries where scope = ? and scope_id = ? and metric = ? limit 1", (scope, scope_id, metric)).fetchone()
                if existing is not None:
                    return None
                self._write_entry(connection, entry)
            return entry
        if any(item.scope == scope and item.scope_id == scope_id and item.metric == metric for item in self._entries):
            return None
        self._entries.append(entry)
        return entry

    def write_opening_balance(self, scope: str, scope_id: str, metric: str, amount: int, *, actor_id: str = "", note: str = "期初结转") -> UsageEntry:
        """Append the one-off ``opening`` line that reconciles history with the ledger.

        ``amount`` is the negated opening gap (``committed - entries_net``), so the
        line reads like a charge that happened before the ledger existed. The
        running total (``usage_committed``) is intentionally left untouched: it is
        already the source of the gap.
        """
        entry = UsageEntry(
            entry_id=f"opening-{uuid.uuid4().hex[:12]}",
            scope=scope,
            scope_id=scope_id,
            metric=metric,
            amount=amount,
            kind="opening",
            note=note,
            actor_id=actor_id,
            created_at=entry_timestamp(),
        )
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("begin immediate")
                self._write_entry(connection, entry)
            return entry
        self._entries.append(entry)
        return entry

    def is_configured(self, scope: str, scope_id: str, metric: str) -> bool:
        if self._storage_path:
            with self._connect() as connection:
                return connection.execute("select 1 from usage_limits where scope = ? and scope_id = ? and metric = ?", (scope, scope_id, metric)).fetchone() is not None
        return (scope, scope_id, metric) in self._limits

    def configured_scope(self, scopes: list[tuple[str, str]], metric: str) -> tuple[str, str] | None:
        return next((scope for scope in scopes if self.is_configured(scope[0], scope[1], metric)), None)

    def reserve_with_fallback(self, scopes: list[tuple[str, str]], metric: str, amount: int, *, reservation_id: str) -> tuple[str, str] | None:
        selected = self.configured_scope(scopes, metric)
        if selected is None:
            return None
        self.reserve(selected[0], selected[1], metric, amount, reservation_id=reservation_id)
        return selected

    def summary(self, scope: str, scope_id: str) -> list[dict[str, int | str]]:
        if self._storage_path:
            with self._connect() as connection:
                rows = connection.execute("""select limits.metric, limits.amount, coalesce(committed.amount, 0), coalesce(reserved.amount, 0)
                    from usage_limits limits
                    left join usage_committed committed on (committed.scope, committed.scope_id, committed.metric) = (limits.scope, limits.scope_id, limits.metric)
                    left join (select scope, scope_id, metric, sum(amount) as amount from usage_reservations group by scope, scope_id, metric) reserved on (reserved.scope, reserved.scope_id, reserved.metric) = (limits.scope, limits.scope_id, limits.metric)
                    where limits.scope = ? and limits.scope_id = ? order by limits.metric""", (scope, scope_id)).fetchall()
            return [{"metric": row[0], "limit": row[1], "used": row[2], "reserved": row[3]} for row in rows]
        metrics = sorted(metric for current_scope, current_id, metric in self._limits if current_scope == scope and current_id == scope_id)
        return [{"metric": metric, "limit": self._limits[(scope, scope_id, metric)], "used": self._committed.get((scope, scope_id, metric), 0), "reserved": self._reserved.get((scope, scope_id, metric), 0)} for metric in metrics]

    def reserve(
        self,
        scope: str,
        scope_id: str,
        metric: str,
        amount: int,
        *,
        reservation_id: str,
    ) -> None:
        if amount < 1:
            raise ValueError("amount must be positive")
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("begin immediate")
                existing = connection.execute("select scope, scope_id, metric, amount from usage_reservations where reservation_id = ?", (reservation_id,)).fetchone()
                if existing:
                    # Compare the accounting fields only: ``created_at`` is
                    # bookkeeping and must not make a retried reserve() fail.
                    if tuple(existing) != (scope, scope_id, metric, amount):
                        raise ValueError("reservation id already belongs to another usage")
                    return
                limit = connection.execute("select amount from usage_limits where scope = ? and scope_id = ? and metric = ?", (scope, scope_id, metric)).fetchone()
                if limit is None:
                    raise QuotaExceeded("quota is not configured")
                committed = connection.execute("select coalesce(amount, 0) from usage_committed where scope = ? and scope_id = ? and metric = ?", (scope, scope_id, metric)).fetchone()
                reserved = connection.execute("select coalesce(sum(amount), 0) from usage_reservations where scope = ? and scope_id = ? and metric = ?", (scope, scope_id, metric)).fetchone()[0]
                if (committed[0] if committed else 0) + reserved + amount > limit[0]:
                    raise QuotaExceeded("quota exceeded")
                connection.execute("insert into usage_reservations (reservation_id, scope, scope_id, metric, amount, created_at) values (?, ?, ?, ?, ?, ?)", (reservation_id, scope, scope_id, metric, amount, entry_timestamp()))
            return
        existing = self._reservations.get(reservation_id)
        if existing is not None:
            if (existing.scope, existing.scope_id, existing.metric, existing.amount) != (scope, scope_id, metric, amount):
                raise ValueError("reservation id already belongs to another usage")
            return
        key = (scope, scope_id, metric)
        limit = self._limits.get(key)
        if limit is None:
            raise QuotaExceeded("quota is not configured")
        current = self._committed.get(key, 0) + self._reserved.get(key, 0)
        if current + amount > limit:
            raise QuotaExceeded("quota exceeded")
        self._reserved[key] = self._reserved.get(key, 0) + amount
        self._reservations[reservation_id] = Reservation(scope, scope_id, metric, amount, entry_timestamp())

    def finalize(self, reservation_id: str) -> None:
        self.finalize_amount(reservation_id)

    def finalize_amount(self, reservation_id: str, amount: int | None = None, *, actor_id: str = "", note: str = "") -> None:
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("begin immediate")
                row = connection.execute("select scope, scope_id, metric, amount from usage_reservations where reservation_id = ?", (reservation_id,)).fetchone()
                if row is None:
                    return
                charge = row[3] if amount is None else amount
                if charge < 0 or charge > row[3]:
                    raise ValueError("charge exceeds reserved amount")
                connection.execute("insert into usage_committed values (?, ?, ?, ?) on conflict(scope, scope_id, metric) do update set amount = usage_committed.amount + excluded.amount", (row[0], row[1], row[2], charge))
                connection.execute("delete from usage_reservations where reservation_id = ?", (reservation_id,))
                self._write_entry(connection, self._charge_entry(row[0], row[1], row[2], charge, reservation_id, actor_id, note))
            return
        reservation = self._reservations.pop(reservation_id, None)
        if reservation is None:
            return
        charge = reservation.amount if amount is None else amount
        if charge < 0 or charge > reservation.amount:
            self._reservations[reservation_id] = reservation
            raise ValueError("charge exceeds reserved amount")
        key = (reservation.scope, reservation.scope_id, reservation.metric)
        self._reserved[key] -= reservation.amount
        self._committed[key] = self._committed.get(key, 0) + charge
        self._entries.append(self._charge_entry(reservation.scope, reservation.scope_id, reservation.metric, charge, reservation_id, actor_id, note))

    @staticmethod
    def _charge_entry(scope: str, scope_id: str, metric: str, charge: int, reservation_id: str, actor_id: str, note: str) -> UsageEntry:
        return UsageEntry(
            entry_id=f"charge-{uuid.uuid4().hex[:12]}",
            scope=scope,
            scope_id=scope_id,
            metric=metric,
            amount=-charge,
            kind="charge",
            reservation_id=reservation_id,
            note=note,
            actor_id=actor_id,
            created_at=entry_timestamp(),
        )

    def release(self, reservation_id: str) -> None:
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("delete from usage_reservations where reservation_id = ?", (reservation_id,))
            return
        reservation = self._reservations.pop(reservation_id, None)
        if reservation is None:
            return
        key = (reservation.scope, reservation.scope_id, reservation.metric)
        self._reserved[key] -= reservation.amount

    @staticmethod
    def _release_entry(scope: str, scope_id: str, metric: str, reservation_id: str, actor_id: str, note: str) -> UsageEntry:
        """Audit line for a sweep-driven release.

        ``amount`` is always 0. ``ledger_invariant()`` and every report derive
        the settled total from entry amounts, so a non-zero release would count
        as a movement that never happened; the line exists to record *that* a
        reservation was dropped and *why*, nothing else.
        """
        return UsageEntry(
            entry_id=f"release-{uuid.uuid4().hex[:12]}",
            scope=scope,
            scope_id=scope_id,
            metric=metric,
            amount=0,
            kind="release",
            reservation_id=reservation_id,
            reference=reservation_id,
            note=note,
            actor_id=actor_id,
            created_at=entry_timestamp(),
        )

    def release_orphan_reservation(self, reservation_id: str, *, note: str, actor_id: str = "system:sweep") -> bool:
        """Delete one leaked reservation and append its ``kind="release"`` line.

        Deliberately separate from :meth:`release`: a normal release happens
        inside a live request where the student's balance snaps back at once, so
        writing a line there would add noise to every single request and disturb
        the existing accounting tests. Only the start-up sweep uses this path,
        because there nobody else is around to explain the vanishing hold.

        Returns ``True`` when a reservation was actually removed, ``False`` when
        the id was already gone (the sweep is idempotent).
        """
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("begin immediate")
                row = connection.execute("select scope, scope_id, metric from usage_reservations where reservation_id = ?", (reservation_id,)).fetchone()
                if row is None:
                    return False
                connection.execute("delete from usage_reservations where reservation_id = ?", (reservation_id,))
                self._write_entry(connection, self._release_entry(row[0], row[1], row[2], reservation_id, actor_id, note))
            return True
        reservation = self._reservations.pop(reservation_id, None)
        if reservation is None:
            return False
        key = (reservation.scope, reservation.scope_id, reservation.metric)
        self._reserved[key] -= reservation.amount
        self._entries.append(self._release_entry(reservation.scope, reservation.scope_id, reservation.metric, reservation_id, actor_id, note))
        return True

    def list_reservations(self) -> list[tuple[str, Reservation]]:
        """Every live reservation as ``(reservation_id, Reservation)``, oldest first."""
        if self._storage_path:
            with self._connect() as connection:
                rows = connection.execute(f"select {RESERVATION_COLUMNS} from usage_reservations order by created_at, rowid").fetchall()
            return [(str(row[0]), _row_to_reservation(row[1:])) for row in rows]
        return list(self._reservations.items())

    def refund(self, entry_id: str, amount: int, *, reason: str = "", actor_id: str = "", request_id: str = "") -> UsageEntry:
        """Return part or all of a settled charge to the student's balance.

        Refunds are themselves ledger lines: the original charge keeps its
        ``amount`` forever and every refund points back through ``reference``.

        A refund is a compensation entry, never a way to hand out credits: it is
        bounded by the original charge and only an operator-visible reason makes
        it auditable. Issuing credits must always go through :meth:`grant`.
        """
        if amount <= 0:
            raise ValueError("refund must be positive")
        if self._storage_path:
            return self._refund_persisted(entry_id, amount, reason, actor_id, request_id)
        return self._refund_in_memory(entry_id, amount, reason, actor_id, request_id)

    def _refund_persisted(self, entry_id: str, amount: int, reason: str, actor_id: str, request_id: str) -> UsageEntry:
        with self._connect() as connection:
            connection.execute("begin immediate")
            if request_id:
                existing = connection.execute(f"select {ENTRY_COLUMNS} from usage_entries where entry_id = ?", (request_id,)).fetchone()
                if existing is not None:
                    return _row_to_entry(existing)
            row = connection.execute(f"select {ENTRY_COLUMNS} from usage_entries where entry_id = ?", (entry_id,)).fetchone()
            if row is None:
                raise KeyError(entry_id)
            original = _row_to_entry(row)
            if original.kind != "charge":
                raise ValueError("only charge entries can be refunded")
            refunded = connection.execute("select coalesce(sum(amount), 0) from usage_entries where kind = 'refund' and reference = ?", (entry_id,)).fetchone()[0]
            if int(refunded or 0) + amount > abs(original.amount):
                raise ValueError("refund exceeds the original charge")
            entry = UsageEntry(
                entry_id=request_id or f"refund-{uuid.uuid4().hex[:12]}",
                scope=original.scope,
                scope_id=original.scope_id,
                metric=original.metric,
                amount=amount,
                kind="refund",
                reference=entry_id,
                note=reason,
                actor_id=actor_id,
                created_at=entry_timestamp(),
            )
            committed_row = connection.execute("select coalesce(amount, 0) from usage_committed where scope = ? and scope_id = ? and metric = ?", (original.scope, original.scope_id, original.metric)).fetchone()
            current = int(committed_row[0]) if committed_row else 0
            connection.execute(
                "insert into usage_committed values (?, ?, ?, ?) on conflict(scope, scope_id, metric) do update set amount = excluded.amount",
                (original.scope, original.scope_id, original.metric, max(0, current - amount)),
            )
            self._write_entry(connection, entry)
        return entry

    def _refund_in_memory(self, entry_id: str, amount: int, reason: str, actor_id: str, request_id: str) -> UsageEntry:
        if request_id:
            existing = next((entry for entry in self._entries if entry.entry_id == request_id), None)
            if existing is not None:
                return existing
        original = next((entry for entry in self._entries if entry.entry_id == entry_id), None)
        if original is None:
            raise KeyError(entry_id)
        if original.kind != "charge":
            raise ValueError("only charge entries can be refunded")
        refunded = sum(entry.amount for entry in self._entries if entry.kind == "refund" and entry.reference == entry_id)
        if refunded + amount > abs(original.amount):
            raise ValueError("refund exceeds the original charge")
        entry = UsageEntry(
            entry_id=request_id or f"refund-{uuid.uuid4().hex[:12]}",
            scope=original.scope,
            scope_id=original.scope_id,
            metric=original.metric,
            amount=amount,
            kind="refund",
            reference=entry_id,
            note=reason,
            actor_id=actor_id,
            created_at=entry_timestamp(),
        )
        key = (original.scope, original.scope_id, original.metric)
        self._committed[key] = max(0, self._committed.get(key, 0) - amount)
        self._entries.append(entry)
        return entry

    def list_entries(
        self,
        *,
        scope: str | None = None,
        scope_id: str | None = None,
        metric: str | None = None,
        limit: int = 50,
        since: str | None = None,
        until: str | None = None,
        before: str | None = None,
        offset: int = 0,
    ) -> list[UsageEntry]:
        """Newest-first ledger lines, filtered by scope, owner, metric and period.

        ``since`` is an inclusive lower bound. ``until`` is an inclusive upper
        bound on the ISO ``created_at`` text; a date-only ``until`` means the
        whole day, so the last day is never dropped. ``before`` is the exclusive
        twin used when the caller already converted a local calendar day into a
        UTC instant (see ``usage.report.utc_window``).
        """
        if limit < 1:
            raise ValueError("limit must be positive")
        if offset < 0:
            raise ValueError("offset cannot be negative")
        if self._storage_path:
            where, params = entry_filters(scope=scope, scope_id=scope_id, metric=metric, since=since, until=until, before=before)
            with self._connect() as connection:
                rows = connection.execute(
                    f"select {ENTRY_COLUMNS} from usage_entries{where} order by created_at desc, rowid desc limit ? offset ?",
                    (*params, limit, offset),
                ).fetchall()
            return [_row_to_entry(row) for row in rows]
        selected = [
            entry
            for entry in self._entries
            if (scope is None or entry.scope == scope)
            and (scope_id is None or entry.scope_id == scope_id)
            and (metric is None or entry.metric == metric)
            and within_period(entry.created_at, since, until)
            and (before is None or entry.created_at < before)
        ]
        return list(reversed(selected))[offset : offset + limit]

    def entries_in_period(
        self,
        *,
        metric: str | None = None,
        kinds: Iterable[str] | None = None,
        since: str | None = None,
        before: str | None = None,
    ) -> list[UsageEntry]:
        """Every ledger line in ``[since, before)``, oldest first — report material.

        Unlike :meth:`list_entries` this is not paginated on purpose: attribution
        has to see each line on its own so a transfer mid-period splits correctly.
        ``before`` is exclusive and always takes a full UTC timestamp, so the
        caller can hand over a timezone-corrected window without the half-open /
        closed ambiguity a date-only bound would create.
        """
        kind_filter = tuple(kinds) if kinds else None
        if self._storage_path:
            where, params = entry_filters(metric=metric, kinds=kind_filter, since=since, before=before)
            with self._connect() as connection:
                rows = connection.execute(f"select {ENTRY_COLUMNS} from usage_entries{where} order by created_at, rowid", params).fetchall()
            return [_row_to_entry(row) for row in rows]
        return [
            entry
            for entry in self._entries
            if (metric is None or entry.metric == metric)
            and (kind_filter is None or entry.kind in kind_filter)
            and (since is None or entry.created_at >= since)
            and (before is None or entry.created_at < before)
        ]

    def entry_for_id(self, entry_id: str) -> UsageEntry | None:
        if self._storage_path:
            with self._connect() as connection:
                row = connection.execute(f"select {ENTRY_COLUMNS} from usage_entries where entry_id = ?", (entry_id,)).fetchone()
            return _row_to_entry(row) if row is not None else None
        return next((entry for entry in self._entries if entry.entry_id == entry_id), None)

    def refunded_total(self, entry_id: str) -> int:
        """Total already refunded against one charge entry."""
        if self._storage_path:
            with self._connect() as connection:
                row = connection.execute("select coalesce(sum(amount), 0) from usage_entries where kind = 'refund' and reference = ?", (entry_id,)).fetchone()
            return int(row[0]) if row is not None else 0
        return sum(entry.amount for entry in self._entries if entry.kind == "refund" and entry.reference == entry_id)

    def ledger_invariant(self, scope: str, scope_id: str, metric: str) -> tuple[int, int, int]:
        """Return ``(committed, entries_net, opening_gap)`` for one scope owner.

        ``usage_committed`` is the fast running total used by quota checks, while
        the entries table is the auditable source of truth. ``entries_net`` counts
        every settled movement (charges as positive, refunds as negative and
        ``opening`` lines through their negative ``amount``), so
        ``committed == entries_net + opening_gap`` always holds. A non-zero gap
        means the running total carries history from before the ledger existed and
        must be reconciled explicitly, never silently at start-up.
        """
        if self._storage_path:
            with self._connect() as connection:
                committed_row = connection.execute("select coalesce(amount, 0) from usage_committed where scope = ? and scope_id = ? and metric = ?", (scope, scope_id, metric)).fetchone()
                committed = int(committed_row[0]) if committed_row else 0
                net_row = connection.execute("select coalesce(sum(amount), 0) from usage_entries where scope = ? and scope_id = ? and metric = ? and kind in ('charge', 'refund', 'opening')", (scope, scope_id, metric)).fetchone()
                net = -int(net_row[0]) if net_row else 0
            return committed, net, committed - net
        committed = self._committed.get((scope, scope_id, metric), 0)
        net = -sum(entry.amount for entry in self._entries if entry.scope == scope and entry.scope_id == scope_id and entry.metric == metric and entry.kind in set(OPENING_KINDS))
        return committed, net, committed - net

    def committed(self, scope: str, scope_id: str, metric: str) -> int:
        if self._storage_path:
            with self._connect() as connection:
                row = connection.execute("select amount from usage_committed where scope = ? and scope_id = ? and metric = ?", (scope, scope_id, metric)).fetchone()
            return row[0] if row else 0
        return self._committed.get((scope, scope_id, metric), 0)


_RELEASE_NOTES = {
    "failed": "启动清理释放：任务已失败，学生未获得作品",
    "missing": "启动清理释放：任务行不存在（孤儿预留）",
    "no_job": "启动清理释放：预留不属于任何任务，发起请求的进程已重启",
}


def sweep_orphan_reservations(
    ledger: UsageLedger,
    *,
    job_state_for: Callable[[str], JobVerdict] | None = None,
) -> dict[str, int]:
    """Release or settle every reservation left behind by the previous process.

    Called once at API start-up. The rule is *not* a TTL — the sweep asks the
    owner of the task what happened to it, because a reservation legitimately
    outlives any fixed window (queue wait plus every retry). Three outcomes:

    ``no_job`` / ``missing`` / ``failed``
        The hold is pointless: the HTTP request is gone, or the task row is
        gone, or the student never got an artefact. Release it and append an
        ``amount=0`` audit line — see :meth:`UsageLedger.release_orphan_reservation`
        for why the line lives only on this path.
    ``succeeded``
        The student already has the work; the crash happened between marking
        the job and charging for it. Re-run ``finalize_amount`` so the money is
        actually taken. **Never release here** — that hands out a free
        generation. ``finalize_amount`` is a single transaction, so a partial
        charge cannot exist.
    ``live`` (queued / running)
        Leave it strictly alone, even if it has waited for days. Killing a live
        hold is worse than a stale one: the running task would then finish for
        free. This is the accepted trade-off.

    The ledger never inspects ``reservation_id`` to guess whether a task exists;
    ``job_state_for`` returns ``no_job`` for ids the caller does not own, so the
    ``-credits`` naming convention stays inside the media module. When no
    callback is supplied every reservation is treated as ``no_job``.

    Every reservation is handled in its own ``try``: one failure is logged and
    counted as ``skipped`` instead of aborting the rest. The function is
    idempotent — a second run finds nothing left and reports zeros.

    Returns ``{released, released_amount, finalized, finalized_amount, kept,
    skipped}``; the amounts let the caller log how much balance came back.
    """
    counts = {"released": 0, "released_amount": 0, "finalized": 0, "finalized_amount": 0, "kept": 0, "skipped": 0}
    for reservation_id, reservation in ledger.list_reservations():
        try:
            verdict = job_state_for(reservation_id) if job_state_for else "no_job"
        except Exception:
            logger.warning("启动清理：查询预留 %s 的任务状态失败，跳过", reservation_id, exc_info=True)
            counts["skipped"] += 1
            continue
        if verdict == "live":
            counts["kept"] += 1
            continue
        if verdict == "succeeded":
            try:
                ledger.finalize_amount(reservation_id, note="启动清理补扣：任务已完成但未结算")
            except Exception:
                logger.warning("启动清理：补扣预留 %s 失败，跳过", reservation_id, exc_info=True)
                counts["skipped"] += 1
                continue
            counts["finalized"] += 1
            counts["finalized_amount"] += reservation.amount
            continue
        note = _RELEASE_NOTES.get(verdict)
        if note is None:
            logger.warning("启动清理：预留 %s 返回了未知状态 %r，跳过", reservation_id, verdict)
            counts["skipped"] += 1
            continue
        try:
            released = ledger.release_orphan_reservation(reservation_id, note=note)
        except Exception:
            logger.warning("启动清理：释放预留 %s 失败，跳过", reservation_id, exc_info=True)
            counts["skipped"] += 1
            continue
        if released:
            counts["released"] += 1
            counts["released_amount"] += reservation.amount
        else:
            # Someone else already cleared it between the snapshot and now.
            counts["skipped"] += 1
    return counts


class PostgresUsageLedger(UsageLedger):
    """Transactional quota ledger shared by API and media-worker instances."""

    def __init__(self, database_url: str) -> None:
        self._limits = {}
        self._committed = {}
        self._reserved = {}
        self._reservations = {}
        self._entries = []
        self._storage_path = None
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL usage ledger requires psycopg") from exc
        self._psycopg = psycopg
        self._database_url = database_url
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("create table if not exists usage_limits (scope text, scope_id text, metric text, amount integer not null, primary key (scope, scope_id, metric))")
            cursor.execute("create table if not exists usage_committed (scope text, scope_id text, metric text, amount integer not null, primary key (scope, scope_id, metric))")
            cursor.execute("create table if not exists usage_reservations (reservation_id text primary key, scope text not null, scope_id text not null, metric text not null, amount integer not null, created_at text not null default '')")
            cursor.execute("create table if not exists usage_entries (entry_id text primary key, scope text not null, scope_id text not null, metric text not null, amount integer not null, kind text not null, reservation_id text not null default '', reference text not null default '', note text not null default '', actor_id text not null default '', created_at text not null)")
            cursor.execute("create index if not exists usage_entries_scope on usage_entries(scope, scope_id, metric)")
            cursor.execute("create index if not exists usage_entries_reference on usage_entries(reference)")
            cursor.execute("create index if not exists usage_entries_created_at on usage_entries(created_at)")
            # ``create table if not exists`` is a no-op on an existing table, so
            # the timestamp needs its own migration statement here too.
            cursor.execute("alter table usage_reservations add column if not exists created_at text not null default ''")

    def _connect(self):
        return self._psycopg.connect(self._database_url)

    def set_limit(self, scope: str, scope_id: str, metric: str, amount: int) -> None:
        if amount < 0:
            raise ValueError("limit cannot be negative")
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("insert into usage_limits values (%s, %s, %s, %s) on conflict(scope, scope_id, metric) do update set amount=excluded.amount", (scope, scope_id, metric, amount))

    def grant(self, scope: str, scope_id: str, metric: str, amount: int, *, actor_id: str = "", note: str = "") -> UsageEntry:
        if amount <= 0:
            raise ValueError("grant must be positive")
        entry = UsageEntry(
            entry_id=f"grant-{uuid.uuid4().hex[:12]}",
            scope=scope,
            scope_id=scope_id,
            metric=metric,
            amount=amount,
            kind="grant",
            note=note,
            actor_id=actor_id,
            created_at=entry_timestamp(),
        )
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("insert into usage_limits values (%s, %s, %s, %s) on conflict(scope, scope_id, metric) do update set amount=usage_limits.amount + excluded.amount", (scope, scope_id, metric, amount))
            self._write_entry(cursor, entry)
        return entry

    @staticmethod
    def _write_entry(cursor, entry: UsageEntry) -> None:
        cursor.execute(
            "insert into usage_entries values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                entry.entry_id,
                entry.scope,
                entry.scope_id,
                entry.metric,
                entry.amount,
                entry.kind,
                entry.reservation_id,
                entry.reference,
                entry.note,
                entry.actor_id,
                entry.created_at,
            ),
        )

    def record_initial_grant(self, scope: str, scope_id: str, metric: str, amount: int, *, actor_id: str = "", note: str = "初始积分") -> UsageEntry | None:
        """Append the initial allowance line only once per scope owner."""
        if amount <= 0:
            return None
        entry = UsageEntry(
            entry_id=f"grant-{uuid.uuid4().hex[:12]}",
            scope=scope,
            scope_id=scope_id,
            metric=metric,
            amount=amount,
            kind="grant",
            note=note,
            actor_id=actor_id,
            created_at=entry_timestamp(),
        )
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select 1 from usage_entries where scope = %s and scope_id = %s and metric = %s limit 1", (scope, scope_id, metric))
            if cursor.fetchone() is not None:
                return None
            self._write_entry(cursor, entry)
        return entry

    def write_opening_balance(self, scope: str, scope_id: str, metric: str, amount: int, *, actor_id: str = "", note: str = "期初结转") -> UsageEntry:
        """Append the one-off ``opening`` line used to reconcile legacy totals."""
        entry = UsageEntry(
            entry_id=f"opening-{uuid.uuid4().hex[:12]}",
            scope=scope,
            scope_id=scope_id,
            metric=metric,
            amount=amount,
            kind="opening",
            note=note,
            actor_id=actor_id,
            created_at=entry_timestamp(),
        )
        with self._connect() as connection, connection.cursor() as cursor:
            self._write_entry(cursor, entry)
        return entry

    def is_configured(self, scope: str, scope_id: str, metric: str) -> bool:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select 1 from usage_limits where scope = %s and scope_id = %s and metric = %s", (scope, scope_id, metric))
            return cursor.fetchone() is not None

    def summary(self, scope: str, scope_id: str) -> list[dict[str, int | str]]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""select limits.metric, limits.amount, coalesce(committed.amount, 0), coalesce(reserved.amount, 0)
                from usage_limits limits
                left join usage_committed committed on (committed.scope, committed.scope_id, committed.metric) = (limits.scope, limits.scope_id, limits.metric)
                left join (select scope, scope_id, metric, sum(amount) as amount from usage_reservations group by scope, scope_id, metric) reserved on (reserved.scope, reserved.scope_id, reserved.metric) = (limits.scope, limits.scope_id, limits.metric)
                where limits.scope = %s and limits.scope_id = %s order by limits.metric""", (scope, scope_id))
            rows = cursor.fetchall()
        return [{"metric": row[0], "limit": row[1], "used": row[2], "reserved": row[3]} for row in rows]

    def reserve(self, scope: str, scope_id: str, metric: str, amount: int, *, reservation_id: str) -> None:
        if amount < 1:
            raise ValueError("amount must be positive")
        requested = (scope, scope_id, metric, amount)
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select scope, scope_id, metric, amount from usage_reservations where reservation_id = %s", (reservation_id,))
            existing = cursor.fetchone()
            if existing is not None:
                if tuple(existing) != requested:
                    raise ValueError("reservation id already belongs to another usage")
                return
            cursor.execute("select amount from usage_limits where scope = %s and scope_id = %s and metric = %s for update", (scope, scope_id, metric))
            limit_row = cursor.fetchone()
            if limit_row is None:
                raise QuotaExceeded("quota is not configured")
            cursor.execute("select scope, scope_id, metric, amount from usage_reservations where reservation_id = %s", (reservation_id,))
            existing = cursor.fetchone()
            if existing is not None:
                if tuple(existing) != requested:
                    raise ValueError("reservation id already belongs to another usage")
                return
            cursor.execute("select coalesce(amount, 0) from usage_committed where scope = %s and scope_id = %s and metric = %s", (scope, scope_id, metric))
            committed = cursor.fetchone()[0]
            cursor.execute("select coalesce(sum(amount), 0) from usage_reservations where scope = %s and scope_id = %s and metric = %s", (scope, scope_id, metric))
            reserved = cursor.fetchone()[0]
            if committed + reserved + amount > limit_row[0]:
                raise QuotaExceeded("quota exceeded")
            cursor.execute("insert into usage_reservations (reservation_id, scope, scope_id, metric, amount, created_at) values (%s, %s, %s, %s, %s, %s)", (reservation_id, scope, scope_id, metric, amount, entry_timestamp()))

    def _finish(self, reservation_id: str, *, commit: bool) -> None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select scope, scope_id, metric, amount from usage_reservations where reservation_id = %s for update", (reservation_id,))
            row = cursor.fetchone()
            if row is None:
                return
            if commit:
                cursor.execute("""insert into usage_committed values (%s, %s, %s, %s)
                    on conflict(scope, scope_id, metric) do update set amount = usage_committed.amount + excluded.amount""", row)
            cursor.execute("delete from usage_reservations where reservation_id = %s", (reservation_id,))

    def finalize(self, reservation_id: str) -> None:
        self.finalize_amount(reservation_id)

    def finalize_amount(self, reservation_id: str, amount: int | None = None, *, actor_id: str = "", note: str = "") -> None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select scope, scope_id, metric, amount from usage_reservations where reservation_id = %s for update", (reservation_id,))
            row = cursor.fetchone()
            if row is None:
                return
            charge = row[3] if amount is None else amount
            if charge < 0 or charge > row[3]:
                raise ValueError("charge exceeds reserved amount")
            cursor.execute("""insert into usage_committed values (%s, %s, %s, %s)
                on conflict(scope, scope_id, metric) do update set amount = usage_committed.amount + excluded.amount""", (row[0], row[1], row[2], charge))
            cursor.execute("delete from usage_reservations where reservation_id = %s", (reservation_id,))
            self._write_entry(cursor, self._charge_entry(row[0], row[1], row[2], charge, reservation_id, actor_id, note))

    def release(self, reservation_id: str) -> None:
        self._finish(reservation_id, commit=False)

    def release_orphan_reservation(self, reservation_id: str, *, note: str, actor_id: str = "system:sweep") -> bool:
        """Postgres twin of :meth:`UsageLedger.release_orphan_reservation`."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select scope, scope_id, metric from usage_reservations where reservation_id = %s for update", (reservation_id,))
            row = cursor.fetchone()
            if row is None:
                return False
            cursor.execute("delete from usage_reservations where reservation_id = %s", (reservation_id,))
            self._write_entry(cursor, self._release_entry(row[0], row[1], row[2], reservation_id, actor_id, note))
        return True

    def list_reservations(self) -> list[tuple[str, Reservation]]:
        """Postgres twin of :meth:`UsageLedger.list_reservations`."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"select {RESERVATION_COLUMNS} from usage_reservations order by created_at, reservation_id")
            rows = cursor.fetchall()
        return [(str(row[0]), _row_to_reservation(row[1:])) for row in rows]

    def refund(self, entry_id: str, amount: int, *, reason: str = "", actor_id: str = "", request_id: str = "") -> UsageEntry:
        if amount <= 0:
            raise ValueError("refund must be positive")
        with self._connect() as connection, connection.cursor() as cursor:
            if request_id:
                cursor.execute(f"select {ENTRY_COLUMNS} from usage_entries where entry_id = %s", (request_id,))
                existing = cursor.fetchone()
                if existing is not None:
                    return _row_to_entry(existing)
            cursor.execute(f"select {ENTRY_COLUMNS} from usage_entries where entry_id = %s for update", (entry_id,))
            row = cursor.fetchone()
            if row is None:
                raise KeyError(entry_id)
            original = _row_to_entry(row)
            if original.kind != "charge":
                raise ValueError("only charge entries can be refunded")
            cursor.execute("select coalesce(sum(amount), 0) from usage_entries where kind = 'refund' and reference = %s", (entry_id,))
            refunded = cursor.fetchone()[0]
            if int(refunded or 0) + amount > abs(original.amount):
                raise ValueError("refund exceeds the original charge")
            entry = UsageEntry(
                entry_id=request_id or f"refund-{uuid.uuid4().hex[:12]}",
                scope=original.scope,
                scope_id=original.scope_id,
                metric=original.metric,
                amount=amount,
                kind="refund",
                reference=entry_id,
                note=reason,
                actor_id=actor_id,
                created_at=entry_timestamp(),
            )
            cursor.execute("select coalesce(amount, 0) from usage_committed where scope = %s and scope_id = %s and metric = %s for update", (original.scope, original.scope_id, original.metric))
            committed_row = cursor.fetchone()
            current = int(committed_row[0]) if committed_row else 0
            cursor.execute(
                "insert into usage_committed values (%s, %s, %s, %s) on conflict(scope, scope_id, metric) do update set amount = excluded.amount",
                (original.scope, original.scope_id, original.metric, max(0, current - amount)),
            )
            self._write_entry(cursor, entry)
        return entry

    def list_entries(
        self,
        *,
        scope: str | None = None,
        scope_id: str | None = None,
        metric: str | None = None,
        limit: int = 50,
        since: str | None = None,
        until: str | None = None,
        before: str | None = None,
        offset: int = 0,
    ) -> list[UsageEntry]:
        """Postgres twin of :meth:`UsageLedger.list_entries`.

        Shares :func:`entry_filters` with the SQLite ledger so the period rules
        (including a date-only ``until`` covering the whole day) cannot drift.
        ``entry_id`` replaces ``rowid`` as the tiebreaker — Postgres has none.
        """
        if limit < 1:
            raise ValueError("limit must be positive")
        if offset < 0:
            raise ValueError("offset cannot be negative")
        where, params = entry_filters(scope=scope, scope_id=scope_id, metric=metric, since=since, until=until, before=before, placeholder="%s")
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"select {ENTRY_COLUMNS} from usage_entries{where} order by created_at desc, entry_id desc limit %s offset %s",
                (*params, limit, offset),
            )
            rows = cursor.fetchall()
        return [_row_to_entry(row) for row in rows]

    def entries_in_period(
        self,
        *,
        metric: str | None = None,
        kinds: Iterable[str] | None = None,
        since: str | None = None,
        before: str | None = None,
    ) -> list[UsageEntry]:
        """Postgres twin of :meth:`UsageLedger.entries_in_period`.

        Defined here on purpose: the base implementation reads the in-memory
        ``self._entries`` list, which is always empty on this backend, so a
        missing override would silently turn the cost report into an empty table
        instead of failing loudly.
        """
        kind_filter = tuple(kinds) if kinds else None
        where, params = entry_filters(metric=metric, kinds=kind_filter, since=since, before=before, placeholder="%s")
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"select {ENTRY_COLUMNS} from usage_entries{where} order by created_at, entry_id", params)
            rows = cursor.fetchall()
        return [_row_to_entry(row) for row in rows]

    def entry_for_id(self, entry_id: str) -> UsageEntry | None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"select {ENTRY_COLUMNS} from usage_entries where entry_id = %s", (entry_id,))
            row = cursor.fetchone()
        return _row_to_entry(row) if row is not None else None

    def refunded_total(self, entry_id: str) -> int:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select coalesce(sum(amount), 0) from usage_entries where kind = 'refund' and reference = %s", (entry_id,))
            row = cursor.fetchone()
        return int(row[0]) if row is not None else 0

    def ledger_invariant(self, scope: str, scope_id: str, metric: str) -> tuple[int, int, int]:
        """Return ``(committed, entries_net, opening_gap)``; see UsageLedger."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select coalesce(amount, 0) from usage_committed where scope = %s and scope_id = %s and metric = %s", (scope, scope_id, metric))
            committed_row = cursor.fetchone()
            cursor.execute("select coalesce(sum(amount), 0) from usage_entries where scope = %s and scope_id = %s and metric = %s and kind in ('charge', 'refund', 'opening')", (scope, scope_id, metric))
            net_row = cursor.fetchone()
        committed = int(committed_row[0]) if committed_row is not None else 0
        net = -int(net_row[0]) if net_row is not None else 0
        return committed, net, committed - net

    def committed(self, scope: str, scope_id: str, metric: str) -> int:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("select coalesce(amount, 0) from usage_committed where scope = %s and scope_id = %s and metric = %s", (scope, scope_id, metric))
            row = cursor.fetchone()
        return row[0] if row is not None else 0
