from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import logging
import secrets
import sqlite3


_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class ShowcaseMedia:
    """One showcase attachment.

    ``path`` is the file name **relative to the store root**, never an absolute
    path, so a restored backup keeps working on another machine. Legacy rows
    may still hold an absolute path; the store migrates the safe ones and falls
    back to them at read time.
    """

    asset_id: str
    organization_id: str
    slot: str
    filename: str
    content_type: str
    size: int
    path: str


class ShowcaseMediaStore:
    """Private media attachments used by the authenticated showcase UI."""

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._database_path = self._root / "showcase-media.sqlite3"
        with self._connect() as connection:
            connection.execute("""create table if not exists showcase_media (
                asset_id text not null, organization_id text not null, slot text not null,
                filename text not null, content_type text not null, size integer not null, path text not null,
                primary key(asset_id, slot)
            )""")
        self._migrate_stored_paths()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _migrate_stored_paths(self) -> None:
        """Rewrites legacy absolute paths as bare file names.

        Runs on every construction (never behind a one-shot flag); see
        ``WorkArtifactStore._migrate_stored_paths`` for the three cases.
        """
        with self._connect() as connection:
            rows = connection.execute("select asset_id, slot, path from showcase_media").fetchall()
            rewrite: list[tuple[str, str, str]] = []
            kept: list[tuple[str, str]] = []
            lost: list[tuple[str, str, str]] = []
            for row in rows:
                stored = row["path"]
                if "/" not in stored and "\\" not in stored:
                    continue
                name = Path(stored.replace("\\", "/")).name
                if not name or name == stored:
                    continue
                if (self._root / name).is_file():
                    rewrite.append((name, row["asset_id"], row["slot"]))
                elif Path(stored).is_file():
                    kept.append((row["asset_id"], stored))
                else:
                    lost.append((name, row["asset_id"], row["slot"]))
            if rewrite or lost:
                connection.executemany("update showcase_media set path = ? where asset_id = ? and slot = ?", rewrite + lost)
        if rewrite or kept or lost:
            _LOGGER.info(
                "showcase media 路径迁移：迁移 %d 行；保留 %d 行（文件在存储目录之外）；%d 行文件缺失，已归一为文件名",
                len(rewrite), len(kept), len(lost),
            )
        for asset_id, stored in kept:
            _LOGGER.warning("showcase media %s 的文件在存储目录之外，已保留原路径：%s", asset_id, stored)
        if lost:
            _LOGGER.warning("%d 条 showcase_media 记录的文件在存储目录中不存在，路径已归一为文件名", len(lost))

    def _resolve_location(self, stored_path: str, asset_id: str) -> Path:
        """Finds the file behind a stored value, preferring this store's root."""
        normalised = stored_path.replace("\\", "/")
        if ".." in Path(normalised).parts:
            raise ValueError(f"showcase media path escapes the storage root: {stored_path!r}")
        root = self._root.resolve()
        candidate = (root / Path(normalised).name).resolve()
        if (candidate == root or root in candidate.parents) and candidate.is_file():
            return candidate
        absolute = Path(stored_path)
        if absolute.is_absolute() and absolute.is_file():
            _LOGGER.warning("showcase media %s 仍指向存储目录之外的文件，正在按旧绝对路径读取：%s", asset_id, stored_path)
            return absolute
        raise FileNotFoundError(stored_path)

    def _resolve(self, media: ShowcaseMedia) -> Path:
        return self._resolve_location(media.path, media.asset_id)

    def _unlink_quietly(self, stored_path: str, asset_id: str) -> None:
        try:
            self._resolve_location(stored_path, asset_id).unlink(missing_ok=True)
        except FileNotFoundError:
            pass

    def save(self, asset_id: str, organization_id: str, slot: str, filename: str, content_type: str, content: bytes) -> ShowcaseMedia:
        safe_name = Path(filename).name or f"{slot}-media"
        stored_name = f"{asset_id}-{slot}-{secrets.token_hex(5)}-{safe_name}"
        (self._root / stored_name).write_bytes(content)
        media = ShowcaseMedia(asset_id, organization_id, slot, safe_name, content_type or "application/octet-stream", len(content), stored_name)
        with self._connect() as connection:
            previous = connection.execute("select path from showcase_media where asset_id = ? and slot = ?", (asset_id, slot)).fetchone()
            connection.execute("""insert into showcase_media values (?, ?, ?, ?, ?, ?, ?)
                on conflict(asset_id, slot) do update set organization_id=excluded.organization_id,
                filename=excluded.filename, content_type=excluded.content_type, size=excluded.size, path=excluded.path""", (
                media.asset_id, media.organization_id, media.slot, media.filename, media.content_type, media.size, media.path,
            ))
        if previous:
            self._unlink_quietly(previous["path"], asset_id)
        return media

    def get(self, asset_id: str, organization_id: str, slot: str) -> ShowcaseMedia:
        with self._connect() as connection:
            row = connection.execute("select * from showcase_media where asset_id = ? and organization_id = ? and slot = ?", (asset_id, organization_id, slot)).fetchone()
        if row is None:
            raise KeyError(asset_id)
        return ShowcaseMedia(row["asset_id"], row["organization_id"], row["slot"], row["filename"], row["content_type"], row["size"], row["path"])

    def read(self, media: ShowcaseMedia) -> bytes:
        return self._resolve(media).read_bytes()

    def delete_for_asset(self, asset_id: str, organization_id: str) -> int:
        """Deletes every stored file and row of one work; returns rows removed.

        Used by the irreversible purge only, so a trashed work keeps its cover
        and preview until it is restored or finally removed.
        """
        with self._connect() as connection:
            rows = connection.execute("select path from showcase_media where asset_id = ? and organization_id = ?", (asset_id, organization_id)).fetchall()
            connection.execute("delete from showcase_media where asset_id = ? and organization_id = ?", (asset_id, organization_id))
        for row in rows:
            self._unlink_quietly(row["path"], asset_id)
        return len(rows)
