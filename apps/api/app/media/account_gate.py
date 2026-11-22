"""排队中的生成任务，在主人被停用或到期之后必须停下并退回积分。

后台停用一个学生、交接停用一个老师、账号有效期到期 —— 这三条路改的都只是
``platform_users`` 里的一行。媒体队列完全不知道这件事：worker 会照常把
任务跑完、照常扣积分，而人已经登不进来。结果是学生花了积分，拿到一件自己
打不开的作品，老师那边也查不出钱去哪了。

判定因此放在 worker 里。它是唯一真正执行任务的进程，也是唯一能在「停用之后、
提交之前」拦得住的地方；不管后台从哪个入口停用，下一轮心跳一定会看到。

这里刻意不复用 ``AuthService``：worker 是独立容器，只需要每个人一个布尔值，
而 ``AuthService`` 带进程内用户缓存 —— 后台刚停用、worker 手里还是旧副本，
任务继续跑，正是要防的那个 bug。每次现查一张表，几行 SQL，没有缓存要失效。
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3


ACTIVE = "active"
INACTIVE = "inactive"
UNKNOWN = "unknown"

# 取消理由直接写进 job.error，教师在「创作任务」页面上看到的就是这两句。
REASON_DISABLED = "账号已停用，任务已取消，积分已退回"
REASON_EXPIRED = "账号已到期，任务已取消，积分已退回"


class MediaOwnerGate:
    """Read-only look at ``platform_users`` for the media worker."""

    def __init__(self, *, storage_path: str | Path | None = None, database_url: str | None = None) -> None:
        if not storage_path and not database_url:
            raise ValueError("owner gate needs a SQLite path or a PostgreSQL URL")
        self._storage_path = Path(storage_path) if storage_path else None
        self._database_url = database_url
        self._psycopg = None
        if database_url:
            try:
                import psycopg
            except ImportError as exc:
                raise RuntimeError("PostgreSQL owner gate requires psycopg") from exc
            self._psycopg = psycopg

    def verdicts(self, user_ids: list[str]) -> dict[str, tuple[str, str]]:
        """Return ``{user_id: (status, reason)}``.

        Missing rows are simply absent from the result — the caller treats an
        absent id as ``UNKNOWN`` and leaves that job alone. A wiped identity
        table must never look like "everybody was disabled".
        """
        wanted = [user_id for user_id in dict.fromkeys(user_ids) if user_id]
        if not wanted:
            return {}
        found: dict[str, tuple[str, str]] = {}
        for user_id, enabled, expires_at in self._rows(wanted):
            if not enabled:
                found[str(user_id)] = (INACTIVE, REASON_DISABLED)
            elif _expired(expires_at):
                found[str(user_id)] = (INACTIVE, REASON_EXPIRED)
            else:
                found[str(user_id)] = (ACTIVE, "")
        return found

    def status(self, user_id: str) -> str:
        return self.verdicts([user_id]).get(user_id, (UNKNOWN, ""))[0]

    def _rows(self, user_ids: list[str]) -> list[tuple[object, ...]]:
        if self._database_url:
            with self._psycopg.connect(self._database_url) as connection, connection.cursor() as cursor:
                cursor.execute(
                    "select user_id, enabled, expires_at from platform_users where user_id = any(%s)",
                    (list(user_ids),),
                )
                return [tuple(row) for row in cursor.fetchall()]
        placeholders = ",".join("?" for _ in user_ids)
        with sqlite3.connect(self._storage_path) as connection:
            try:
                rows = connection.execute(
                    f"select user_id, enabled, expires_at from platform_users where user_id in ({placeholders})",
                    user_ids,
                ).fetchall()
            except sqlite3.OperationalError:
                # 新库/测试库还没建身份表：说不清就先别动任务。
                return []
        return [tuple(row) for row in rows]


def _expired(value: object) -> bool:
    """``expires_at`` is stored as ISO text in both backends."""
    if not value:
        return False
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment <= datetime.now(timezone.utc)
