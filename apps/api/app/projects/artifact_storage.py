from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import logging
import secrets
import sqlite3


_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkArtifact:
    """One uploaded work file.

    ``path`` is the file name **relative to the store root**, never an absolute
    path: the root moves with the backup, so only the name is portable. Legacy
    rows may still carry an absolute path; ``WorkArtifactStore`` migrates those
    that it can prove safe and falls back to them at read time.
    """

    asset_id: str
    organization_id: str
    filename: str
    content_type: str
    size: int
    path: str


class WorkArtifactStore:
    """Private uploaded project files, kept separate from public work metadata."""

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._database_path = self._root / "work-artifacts.sqlite3"
        with self._connect() as connection:
            connection.execute("create table if not exists work_artifacts (asset_id text primary key, organization_id text not null, filename text not null, content_type text not null, size integer not null, path text not null)")
        self._migrate_stored_paths()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _migrate_stored_paths(self) -> None:
        """Rewrites legacy absolute paths as bare file names.

        Runs on every construction (never behind a one-shot flag) and sorts
        each row into three cases:

        * the file sits in this store's root  -> rewrite to its file name;
        * the file exists outside the root    -> keep the original value, warn;
        * the file is gone                    -> rewrite to its file name anyway,
          so "no separators in the path column" stays an invariant.
        """
        with self._connect() as connection:
            rows = connection.execute("select asset_id, path from work_artifacts").fetchall()
            rewrite: list[tuple[str, str]] = []
            kept: list[tuple[str, str]] = []
            lost: list[tuple[str, str]] = []
            for row in rows:
                stored = row["path"]
                if "/" not in stored and "\\" not in stored:
                    continue
                name = Path(stored.replace("\\", "/")).name
                if not name or name == stored:
                    continue
                if (self._root / name).is_file():
                    rewrite.append((name, row["asset_id"]))
                elif Path(stored).is_file():
                    kept.append((row["asset_id"], stored))
                else:
                    lost.append((name, row["asset_id"]))
            if rewrite or lost:
                connection.executemany("update work_artifacts set path = ? where asset_id = ?", rewrite + lost)
        if rewrite or kept or lost:
            _LOGGER.info(
                "work artifacts 路径迁移：迁移 %d 行；保留 %d 行（文件在存储目录之外）；%d 行文件缺失，已归一为文件名",
                len(rewrite), len(kept), len(lost),
            )
        for asset_id, stored in kept:
            _LOGGER.warning("work artifact %s 的文件在存储目录之外，已保留原路径：%s", asset_id, stored)
        if lost:
            _LOGGER.warning("%d 条 work_artifacts 记录的文件在存储目录中不存在，路径已归一为文件名", len(lost))

    def _resolve_location(self, stored_path: str, asset_id: str) -> Path:
        """Finds the file behind a stored value, preferring this store's root.

        Legacy rows may still hold an absolute path pointing outside the root;
        that location is only used as a last resort, with a warning, so a
        restored copy never depends on it.
        """
        normalised = stored_path.replace("\\", "/")
        if ".." in Path(normalised).parts:
            raise ValueError(f"artifact path escapes the storage root: {stored_path!r}")
        root = self._root.resolve()
        candidate = (root / Path(normalised).name).resolve()
        if (candidate == root or root in candidate.parents) and candidate.is_file():
            return candidate
        absolute = Path(stored_path)
        if absolute.is_absolute() and absolute.is_file():
            _LOGGER.warning("work artifact %s 仍指向存储目录之外的文件，正在按旧绝对路径读取：%s", asset_id, stored_path)
            return absolute
        raise FileNotFoundError(stored_path)

    def _resolve(self, artifact: WorkArtifact) -> Path:
        return self._resolve_location(artifact.path, artifact.asset_id)

    def save(self, asset_id: str, organization_id: str, filename: str, content_type: str, content: bytes) -> WorkArtifact:
        safe_name = Path(filename).name or "uploaded-work"
        stored_name = f"{asset_id}-{secrets.token_hex(5)}-{safe_name}"
        (self._root / stored_name).write_bytes(content)
        artifact = WorkArtifact(asset_id, organization_id, safe_name, content_type or "application/octet-stream", len(content), stored_name)
        with self._connect() as connection:
            connection.execute("insert into work_artifacts values (?, ?, ?, ?, ?, ?) on conflict(asset_id) do update set filename=excluded.filename, content_type=excluded.content_type, size=excluded.size, path=excluded.path", (artifact.asset_id, artifact.organization_id, artifact.filename, artifact.content_type, artifact.size, artifact.path))
        return artifact

    def get(self, asset_id: str, organization_id: str) -> WorkArtifact:
        with self._connect() as connection:
            row = connection.execute("select * from work_artifacts where asset_id = ? and organization_id = ?", (asset_id, organization_id)).fetchone()
        if row is None:
            raise KeyError(asset_id)
        return WorkArtifact(row["asset_id"], row["organization_id"], row["filename"], row["content_type"], row["size"], row["path"])

    def read(self, artifact: WorkArtifact) -> bytes:
        return self._resolve(artifact).read_bytes()

    def delete(self, asset_id: str, organization_id: str) -> None:
        artifact = self.get(asset_id, organization_id)
        try:
            self._resolve(artifact).unlink(missing_ok=True)
        except FileNotFoundError:
            pass
        with self._connect() as connection:
            connection.execute("delete from work_artifacts where asset_id = ? and organization_id = ?", (asset_id, organization_id))
