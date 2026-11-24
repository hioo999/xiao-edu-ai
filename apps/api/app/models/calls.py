from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


# ``reference`` is the join key back to the credit ledger: the same value that
# lands in ``usage_entries.reference`` (a media job id, an asset id, a cover job
# id). Without it the two logs answer different questions — "which provider ran"
# and "who paid" — and nobody can line them up afterwards. Tokens are recorded
# because media is billed per job while text is billed per token; a cost report
# that only counts calls cannot tell a 200-token reply from a 4000-token one.
CALL_COLUMNS = "organization_id, provider_id, capability, outcome, created_at, model_id, input_tokens, output_tokens, reference"

# Column additions applied to databases created before cost attribution existed.
# Declared with defaults so old rows stay valid and old writers keep working.
ADDED_COLUMNS = (
    ("model_id", "text not null default ''"),
    ("input_tokens", "integer not null default 0"),
    ("output_tokens", "integer not null default 0"),
    ("reference", "text not null default ''"),
)


@dataclass(frozen=True)
class ModelCall:
    organization_id: str
    provider_id: str
    capability: str
    outcome: str
    created_at: str
    # Added last with defaults: rows written before these columns existed must
    # still load, and every positional ``ModelCall(...)`` call site keeps working.
    model_id: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    reference: str = ""


class ModelCallLog:
    def __init__(self, storage_path: str | Path | None = None) -> None:
        self._calls: list[ModelCall] = []
        self._storage_path = Path(storage_path) if storage_path else None
        if self._storage_path:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(self._storage_path) as connection:
                connection.execute("create table if not exists model_calls (organization_id text not null, provider_id text not null, capability text not null, outcome text not null, created_at text not null)")
                self._ensure_columns(connection)

    @staticmethod
    def _ensure_columns(connection: sqlite3.Connection) -> None:
        existing = {row[1] for row in connection.execute("pragma table_info(model_calls)")}
        for name, declaration in ADDED_COLUMNS:
            if name in existing:
                continue
            try:
                connection.execute(f"alter table model_calls add column {name} {declaration}")
            except sqlite3.OperationalError:
                # api / worker / enrichment 三个进程同时启动会一起跑到这里。
                # 输的那一方拿到的是 "duplicate column name"（或锁超时后才轮到它），
                # 只要列最终存在就算成功 —— 为此让进程启动失败不值得。
                present = {row[1] for row in connection.execute("pragma table_info(model_calls)")}
                if name not in present:
                    raise

    def record(
        self,
        organization_id: str,
        provider_id: str,
        capability: str,
        outcome: str,
        *,
        model_id: str = "",
        input_tokens: int = 0,
        output_tokens: int = 0,
        reference: str = "",
    ) -> None:
        call = ModelCall(
            organization_id,
            provider_id,
            capability,
            outcome,
            datetime.now(timezone.utc).isoformat(),
            model_id or "",
            max(0, int(input_tokens or 0)),
            max(0, int(output_tokens or 0)),
            reference or "",
        )
        self._calls.append(call)
        if self._storage_path:
            with sqlite3.connect(self._storage_path) as connection:
                connection.execute(
                    f"insert into model_calls ({CALL_COLUMNS}) values (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (call.organization_id, call.provider_id, call.capability, call.outcome, call.created_at, call.model_id, call.input_tokens, call.output_tokens, call.reference),
                )

    def summary(self, organization_id: str) -> list[dict[str, object]]:
        """Cost view: one row per provider/model/capability/outcome with token totals."""
        if self._storage_path:
            with sqlite3.connect(self._storage_path) as connection:
                rows = connection.execute(
                    "select provider_id, model_id, capability, outcome, count(*), coalesce(sum(input_tokens), 0), coalesce(sum(output_tokens), 0) from model_calls where organization_id = ? group by provider_id, model_id, capability, outcome",
                    (organization_id,),
                ).fetchall()
            return [self._summary_row(row) for row in rows]
        grouped: dict[tuple[str, str, str, str], list[int]] = {}
        for call in self._calls:
            if call.organization_id != organization_id:
                continue
            key = (call.provider_id, call.model_id, call.capability, call.outcome)
            bucket = grouped.setdefault(key, [0, 0, 0])
            bucket[0] += 1
            bucket[1] += call.input_tokens
            bucket[2] += call.output_tokens
        return [self._summary_row((*key, *value)) for key, value in grouped.items()]

    @staticmethod
    def _summary_row(row: tuple) -> dict[str, object]:
        return {
            "providerId": row[0],
            "modelId": row[1],
            "capability": row[2],
            "outcome": row[3],
            "count": row[4],
            "inputTokens": row[5],
            "outputTokens": row[6],
        }

    def recent(
        self,
        organization_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
        provider_id: str | None = None,
        capability: str | None = None,
        outcome: str | None = None,
        reference: str | None = None,
    ) -> list[ModelCall]:
        if self._storage_path:
            with sqlite3.connect(self._storage_path) as connection:
                clauses = ["organization_id = ?"]
                values: list[object] = [organization_id]
                for field, value in (("provider_id", provider_id), ("capability", capability), ("outcome", outcome), ("reference", reference)):
                    if value:
                        clauses.append(f"{field} = ?")
                        values.append(value)
                values.extend([limit, offset])
                rows = connection.execute(f"select {CALL_COLUMNS} from model_calls where {' and '.join(clauses)} order by created_at desc limit ? offset ?", values).fetchall()
            return [ModelCall(*row) for row in rows]
        calls = [
            call for call in reversed(self._calls)
            if call.organization_id == organization_id
            and (not provider_id or call.provider_id == provider_id)
            and (not capability or call.capability == capability)
            and (not outcome or call.outcome == outcome)
            and (not reference or call.reference == reference)
        ]
        return calls[offset:offset + limit]


class PostgresModelCallLog:
    """PostgreSQL implementation for high-volume model call observability."""

    def __init__(self, database_url: str) -> None:
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL model call logging requires psycopg") from exc
        self._psycopg = psycopg
        self._database_url = database_url
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("create table if not exists model_calls (organization_id text not null, provider_id text not null, capability text not null, outcome text not null, created_at timestamptz not null)")
            # ``if not exists`` keeps this safe on every process start, and old rows
            # get the defaults instead of a null the reader has to guard everywhere.
            for name, declaration in ADDED_COLUMNS:
                cursor.execute(f"alter table model_calls add column if not exists {name} {declaration}")
            cursor.execute("create index if not exists model_calls_organization_created_idx on model_calls (organization_id, created_at desc)")
            cursor.execute("create index if not exists model_calls_reference_idx on model_calls (reference)")

    def _connect(self):
        return self._psycopg.connect(self._database_url)

    def record(
        self,
        organization_id: str,
        provider_id: str,
        capability: str,
        outcome: str,
        *,
        model_id: str = "",
        input_tokens: int = 0,
        output_tokens: int = 0,
        reference: str = "",
    ) -> None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "insert into model_calls (organization_id, provider_id, capability, outcome, created_at, model_id, input_tokens, output_tokens, reference) values (%s, %s, %s, %s, now(), %s, %s, %s, %s)",
                (organization_id, provider_id, capability, outcome, model_id or "", max(0, int(input_tokens or 0)), max(0, int(output_tokens or 0)), reference or ""),
            )

    def summary(self, organization_id: str) -> list[dict[str, object]]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "select provider_id, model_id, capability, outcome, count(*), coalesce(sum(input_tokens), 0), coalesce(sum(output_tokens), 0) from model_calls where organization_id = %s group by provider_id, model_id, capability, outcome",
                (organization_id,),
            )
            return [ModelCallLog._summary_row(row) for row in cursor.fetchall()]

    def recent(
        self,
        organization_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
        provider_id: str | None = None,
        capability: str | None = None,
        outcome: str | None = None,
        reference: str | None = None,
    ) -> list[ModelCall]:
        clauses = ["organization_id = %s"]
        values: list[object] = [organization_id]
        for field, value in (("provider_id", provider_id), ("capability", capability), ("outcome", outcome), ("reference", reference)):
            if value:
                clauses.append(f"{field} = %s")
                values.append(value)
        values.extend([limit, offset])
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"select organization_id, provider_id, capability, outcome, created_at::text, model_id, input_tokens, output_tokens, reference from model_calls where {' and '.join(clauses)} order by created_at desc limit %s offset %s", values)
            return [ModelCall(*row) for row in cursor.fetchall()]
