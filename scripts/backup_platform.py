from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import posixpath
import sqlite3
import sys
import tarfile
import tempfile
import uuid

from cryptography.fernet import Fernet, InvalidToken


DATABASE_NAME = "platform.db"
KEY_NAME = "platform.db.provider-key"
KEY_ARCHIVE_NAME = "provider-encryption.key"
ENV_KEY_ARCHIVE_NAME = "provider-encryption.key.env"
MANIFEST_NAME = "manifest.json"
# Bumped from /2: /3 manifests carry a full per-member list and a sha256 digest
# for every regular file, which restore uses to reject injected/omitted members.
BACKUP_FORMAT = "platform-backup/3"
SQLITE_MAGIC = b"SQLite format 3\x00"

# Everything stored beside platform.db. Most of these are directories holding
# blobs plus a local SQLite manifest, but ``deployments``, ``work-interactions``
# and ``learning`` are SQLite *files* whose path is the storage root itself, so
# the type is detected per entry instead of being assumed.
PLATFORM_ENTRIES = (
    "course-materials",
    "generated-assets",
    "work-artifacts",
    "showcase-media",
    "deployments",
    "work-interactions",
    "learning",
)


def normalize_member_name(name: str) -> str:
    """Canonical tar member name, shared by both backup and restore.

    tarfile strips a trailing ``/`` from directory members when reading a tar
    and preserves a leading ``./`` on raw names, while the archive producer
    records arcnames without either. Both sides must compare this same
    canonical form.

    This function is intentionally duplicated in the other script: the two
    scripts are standalone entry points, and a recovery script must not
    gain a third-party import just to share ten lines. Keep both copies
    byte-identical.
    """

    canonical = posixpath.normpath(name)
    return "" if canonical == "." else canonical


class BackupIndex:
    """Collects every tar member and the digest of every regular file.

    A tarfile opened in ``w:gz`` mode cannot reliably ``extractfile()`` members
    it has just written, so digests are computed from the exact source bytes at
    the moment each member is added, not by re-reading the finished archive.
    SQLite members are hashed from the consistent snapshot, never the live file.
    """

    def __init__(self) -> None:
        self.members: set[str] = set()
        self.files: dict[str, str] = {}

    def _claim(self, arcname: str) -> str:
        canonical = normalize_member_name(arcname)
        if not canonical or canonical == MANIFEST_NAME:
            raise ValueError(f"refusing to record an invalid backup member: {arcname!r}")
        if canonical in self.members:
            raise ValueError(f"duplicate backup member: {canonical}")
        self.members.add(canonical)
        return canonical

    def add_directory(self, arcname: str) -> None:
        """Records a directory member (directories carry no digest)."""

        self._claim(arcname)

    def add_file(self, arcname: str, digest: str) -> None:
        """Records a regular file member together with its sha256."""

        canonical = self._claim(arcname)
        self.files[canonical] = digest

    def as_manifest_fields(self) -> tuple[list[str], dict[str, str]]:
        """Returns sorted ``members`` and ``files`` for a deterministic manifest."""

        members = sorted(self.members)
        files = {name: self.files[name] for name in sorted(self.files)}
        return members, files


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_sqlite(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(len(SQLITE_MAGIC)) == SQLITE_MAGIC
    except OSError:
        return False


def _snapshot_sqlite(source: Path, workspace: Path) -> Path:
    """Copies a live SQLite database through the backup API instead of `read()`.

    A plain byte copy can catch a half-checkpointed page set; the backup API
    yields a transactionally consistent snapshot even while the app keeps writing.
    """

    target = workspace / f"{uuid.uuid4().hex}.sqlite3"
    with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as origin, sqlite3.connect(target) as copy:
        origin.backup(copy)
    return target


def _add_path(
    archive: tarfile.TarFile,
    source: Path,
    arcname: str,
    workspace: Path,
    index: BackupIndex,
) -> dict[str, object]:
    """Archives one file or directory tree, snapshotting every SQLite database.

    Every regular file's sha256 is recorded in ``index`` from the exact bytes
    handed to tarfile, so restore can verify the package without re-reading a
    half-written archive. SQLite files are hashed from their snapshot, which is
    both the bytes in the tar and a transactionally consistent copy.
    """

    if source.is_dir():
        archive.add(source, arcname=arcname, recursive=False)
        index.add_directory(arcname)
        files = 0
        total = 0
        for child in sorted(source.iterdir()):
            stats = _add_path(archive, child, f"{arcname}/{child.name}", workspace, index)
            files += int(stats.get("files", 0))
            total += int(stats["bytes"])
        return {"type": "dir", "files": files, "bytes": total}
    if _is_sqlite(source):
        snapshot = _snapshot_sqlite(source, workspace)
        archive.add(snapshot, arcname=arcname)
        index.add_file(arcname, _sha256(snapshot))
        return {"type": "file", "files": 1, "bytes": snapshot.stat().st_size}
    archive.add(source, arcname=arcname)
    index.add_file(arcname, _sha256(source))
    return {"type": "file", "files": 1, "bytes": source.stat().st_size}


def _add_bytes(archive: tarfile.TarFile, arcname: str, content: bytes, index: BackupIndex) -> None:
    info = tarfile.TarInfo(arcname)
    info.size = len(content)
    info.mode = 0o600
    info.mtime = int(datetime.now(timezone.utc).timestamp())
    archive.addfile(info, io.BytesIO(content))
    index.add_file(arcname, hashlib.sha256(content).hexdigest())


def _key_archives(data_dir: Path) -> list[tuple[str, bytes, str]]:
    """Collects every key this host has, without ever echoing key material."""

    collected: list[tuple[str, bytes, str]] = []

    def add(source: str, content: bytes, archive_name: str) -> None:
        if not content or any(content == existing for _, existing, _ in collected):
            return
        collected.append((source, content, archive_name))

    file_key = data_dir / KEY_NAME
    if file_key.exists():
        add("file", file_key.read_bytes().strip(), KEY_ARCHIVE_NAME)
    # The environment key is the one that only exists in .env, so a backup that
    # skips it restores a system where half the providers are undecryptable.
    environment_key = os.getenv("PROVIDER_ENCRYPTION_KEY")
    if environment_key:
        add("env", environment_key.encode().strip(), ENV_KEY_ARCHIVE_NAME)
    for alternate in sorted(data_dir.glob(f"{KEY_NAME}.alt.*")):
        suffix = alternate.name.removeprefix(KEY_NAME)
        add("alt", alternate.read_bytes().strip(), f"{KEY_ARCHIVE_NAME}{suffix}")
    return collected


def _check_provider_keys(snapshot_path: Path, keys: list[bytes]) -> tuple[int, str]:
    """Self-check: how many provider rows would this archive fail to open?

    A diagnostic must never break the backup itself - the archive is what you
    reach for when things have already gone wrong - so an unexpected schema is
    reported in the manifest instead of raising.
    """

    if not keys:
        return 0, "skipped (no archived keys)"
    fernets: list[Fernet] = []
    for key in keys:
        try:
            fernets.append(Fernet(key))
        except (TypeError, ValueError):
            continue
    with sqlite3.connect(snapshot_path) as connection:
        table = connection.execute("select 1 from sqlite_master where type = 'table' and name = 'model_providers'").fetchone()
        if table is None:
            return 0, "skipped (no model_providers table)"
        columns = {row[1] for row in connection.execute("pragma table_info(model_providers)")}
        if "encrypted_api_key" not in columns:
            return 0, "skipped (no encrypted_api_key column)"
        rows = connection.execute("select encrypted_api_key from model_providers").fetchall()
    unreadable = 0
    for (encrypted,) in rows:
        if not any(_decrypts(fernet, encrypted) for fernet in fernets):
            unreadable += 1
    return unreadable, f"checked ({len(rows)} provider keys, {unreadable} unreadable)"


def _decrypts(fernet: Fernet, encrypted: object) -> bool:
    try:
        fernet.decrypt(str(encrypted).encode())
        return True
    except InvalidToken:
        return False


def _database_objects(snapshot_path: Path) -> int:
    with sqlite3.connect(snapshot_path) as connection:
        row = connection.execute("select count(*) from sqlite_master").fetchone()
    return int(row[0]) if row else 0


def backup_platform(data_dir: Path, output_dir: Path, keep: int) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive_path = output_dir / f"platform-backup-{timestamp}.tar.gz"
    database_path = data_dir / "platform.db"

    with tempfile.TemporaryDirectory() as temporary_directory:
        workspace = Path(temporary_directory)
        snapshot_path = workspace / DATABASE_NAME
        # SQLite's backup API, not a file copy: the snapshot stays consistent
        # while the API keeps writing.
        with sqlite3.connect(database_path) as source, sqlite3.connect(snapshot_path) as destination:
            source.backup(destination)

        entries: dict[str, dict[str, object]] = {}
        missing: list[str] = []
        index = BackupIndex()
        key_entries = _key_archives(data_dir)
        keys = [content for _, content, _ in key_entries]
        key_sources = [
            {"source": source, "file": archive_name, "sha256_8": hashlib.sha256(content).hexdigest()[:8]}
            for source, content, archive_name in key_entries
        ]
        unreadable, provider_key_check = _check_provider_keys(snapshot_path, keys)
        with tarfile.open(archive_path, "w:gz", dereference=True) as archive:
            archive.add(snapshot_path, arcname=DATABASE_NAME)
            index.add_file(DATABASE_NAME, _sha256(snapshot_path))
            entries[DATABASE_NAME] = {"type": "file", "bytes": snapshot_path.stat().st_size}
            for _, content, archive_name in key_entries:
                _add_bytes(archive, archive_name, content, index)
            for entry_name in PLATFORM_ENTRIES:
                entry = data_dir / entry_name
                if not entry.exists():
                    missing.append(entry_name)
                    continue
                stats = _add_path(archive, entry, entry_name, workspace, index)
                # Directory entries report how many files they carried; a single
                # file entry is described by its type and size alone.
                entries[entry_name] = stats if stats["type"] == "dir" else {"type": stats["type"], "bytes": stats["bytes"]}

            members, files = index.as_manifest_fields()
            # 边界说明：manifest 与数据在同一个 tar 包里，没有外部签名。下面这份
            # 逐成员清单和逐文件 sha256 能防的是传输损坏、半截包、误合并、粗心
            # 篡改；它不防「持有者可写包」的恶意篡改 —— 攻击者能同时改 manifest
            # 和数据。别把它当成签名，别让下一个人误以为这是签名。
            manifest = {
                "format": BACKUP_FORMAT,
                "createdAt": datetime.now(timezone.utc).isoformat(),
                "database": {
                    "sha256": _sha256(snapshot_path),
                    "bytes": snapshot_path.stat().st_size,
                    "objects": _database_objects(snapshot_path),
                },
                "entries": entries,
                "keyIncluded": bool(keys),
                "keySources": [source["source"] for source in key_sources],
                "keys": key_sources,
                "providerKeyCheck": provider_key_check,
                "missing": missing,
                "members": members,
                "files": files,
            }
            manifest_path = workspace / MANIFEST_NAME
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            # manifest.json itself is deliberately NOT recorded in members/files:
            # it cannot contain its own digest, and restore excludes it from the
            # reconciled member set.
            archive.add(manifest_path, arcname=MANIFEST_NAME)

        if unreadable:
            print(
                f"warning: 本次备份只归档了 {len(keys)} 把密钥，但库中有 {unreadable} 条供应商记录的 Key 无法用已归档的密钥解密。"
                "请确认 PROVIDER_ENCRYPTION_KEY 是否已导出，否则这份备份恢复后将缺少这些供应商。",
                file=sys.stderr,
            )

    archives = sorted(output_dir.glob("platform-backup-*.tar.gz"), key=lambda path: path.stat().st_mtime, reverse=True)
    for stale_archive in archives[keep:]:
        stale_archive.unlink()
    return archive_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a consistent backup of the platform SQLite database and files.")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--keep", type=int, default=7)
    arguments = parser.parse_args()
    if arguments.keep < 1:
        raise SystemExit("--keep must be at least 1")
    archive_path = backup_platform(arguments.data_dir, arguments.output_dir, arguments.keep)
    print(archive_path)


if __name__ == "__main__":
    main()
