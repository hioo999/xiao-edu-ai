import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys
import tarfile

import pytest
from cryptography.fernet import Fernet

from scripts.backup_platform import backup_platform, normalize_member_name
from scripts.restore_platform import main as restore_main
from scripts.restore_platform import restore_platform


pytestmark = pytest.mark.unit

VERIFIABLE_FORMAT = "platform-backup/3"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _seed_data_dir(data_dir: Path) -> tuple[Path, bytes]:
    """Builds a data directory shaped like a real deployment.

    ``model_providers`` mirrors the real schema from ``models/registry.py`` so
    the backup's key self-check actually runs instead of skipping the table, and
    the row is sealed with the archived key so the check has something to open.
    """

    data_dir.mkdir()
    key = Fernet.generate_key()
    with sqlite3.connect(data_dir / "platform.db") as connection:
        connection.execute("""
            create table model_providers (
                provider_id text primary key,
                organization_id text,
                capability text not null,
                region text not null,
                priority integer not null,
                encrypted_api_key text not null,
                provider_kind text not null,
                model_id text not null,
                base_url text not null,
                enabled integer not null,
                model_catalog text not null default '[]'
            )
        """)
        connection.execute(
            "insert into model_providers values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("platform-deepseek-text", None, "text", "domestic", 20, Fernet(key).encrypt(b"sk-archived").decode(), "deepseek", "deepseek-chat", "https://api.deepseek.com", 1, "[]"),
        )
    for directory_name in ("course-materials", "generated-assets", "work-artifacts", "showcase-media"):
        directory = data_dir / directory_name
        directory.mkdir()
        (directory / "payload.bin").write_bytes(directory_name.encode())
    # deployments / work-interactions / learning store SQLite data *at* the path
    # itself, so they are files, not directories.
    for file_name in ("deployments", "work-interactions", "learning"):
        with sqlite3.connect(data_dir / file_name) as connection:
            connection.execute("create table sample (value text)")
            connection.execute("insert into sample values (?)", (file_name,))
    key_path = data_dir / "platform.db.provider-key"
    key_path.write_bytes(key)
    return key_path, key


def _verifiable_manifest(members: dict[str, bytes], directories: tuple[str, ...] = ()) -> dict[str, object]:
    """Builds a /3 manifest that genuinely verifies the given members.

    This deliberately derives every digest from the bytes in the archive, so
    the tampering tests fail for the right reason (injected/changed member) and
    not because of an unrelated malformed manifest.
    """

    files = {name: hashlib.sha256(content).hexdigest() for name, content in members.items()}
    all_members = sorted(set(files) | {normalize_member_name(directory) for directory in directories})
    return {
        "format": VERIFIABLE_FORMAT,
        "createdAt": "2026-11-06T00:00:00+00:00",
        "database": {
            "sha256": files["platform.db"],
            "bytes": len(members["platform.db"]),
            "objects": 1,
        },
        "entries": {},
        "keyIncluded": False,
        "keySources": [],
        "keys": [],
        "providerKeyCheck": "skipped (no archived keys)",
        "missing": [],
        "members": all_members,
        "files": files,
    }


def _write_archive(
    archive_path: Path,
    members: dict[str, bytes],
    *,
    manifest: dict[str, object] | None = None,
    directories: tuple[str, ...] = (),
    legacy: bool = False,
) -> Path:
    """Writes a backup-shaped tar.

    By default it attaches a *verifiable* /3 manifest derived from the supplied
    members, so tests exercise the same manifest checks production does. Pass
    ``legacy=True`` to omit the manifest (old-format package), or an explicit
    ``manifest`` to inject a tampered / old-format one.
    """

    effective_manifest = manifest
    if effective_manifest is None and not legacy:
        effective_manifest = _verifiable_manifest(members, directories)
    with tarfile.open(archive_path, "w:gz") as archive:
        for directory_name in directories:
            info = tarfile.TarInfo(directory_name)
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            archive.addfile(info)
        for name, content in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
        if effective_manifest is not None:
            payload = json.dumps(effective_manifest).encode("utf-8")
            info = tarfile.TarInfo("manifest.json")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return archive_path


def test_restore_platform_restores_allowed_backup_content(tmp_path) -> None:
    archive_path = _write_archive(tmp_path / "backup.tar.gz", {"platform.db": b"database"})
    destination = tmp_path / "restored"

    restore_platform(archive_path, destination)

    assert (destination / "platform.db").read_bytes() == b"database"


def test_restore_platform_rejects_path_traversal(tmp_path) -> None:
    archive_path = tmp_path / "unsafe.tar.gz"
    payload = tmp_path / "payload"
    payload.write_text("unsafe")
    with tarfile.open(archive_path, "w:gz") as archive:
        archive.add(payload, arcname="../unsafe")

    with pytest.raises(ValueError, match="unsafe path"):
        restore_platform(archive_path, tmp_path / "restored")


def test_backup_and_restore_round_trip_every_storage_root(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    data_dir = tmp_path / "data"
    key_path, key = _seed_data_dir(data_dir)

    archive_path = backup_platform(data_dir, tmp_path / "backups", keep=7)
    with tarfile.open(archive_path) as archive:
        names = set(archive.getnames())
        manifest = json.loads(archive.extractfile("manifest.json").read())
        archived_key = archive.extractfile("provider-encryption.key").read()

    assert manifest["format"] == VERIFIABLE_FORMAT
    assert manifest["keyIncluded"] is True
    # The checksum covers the SQLite snapshot, which only the restored copy can
    # reproduce byte for byte (a live database file keeps a different page layout).
    assert manifest["database"]["objects"] >= 1
    assert manifest["entries"]["work-artifacts"] == {"type": "dir", "files": 1, "bytes": len("work-artifacts")}
    assert manifest["entries"]["deployments"]["type"] == "file"
    assert manifest["entries"]["learning"]["type"] == "file"
    assert manifest["missing"] == []
    # The self-check really ran against the real schema and opened the row.
    assert manifest["providerKeyCheck"] == "checked (1 provider keys, 0 unreadable)"
    assert archived_key == key_path.read_bytes()
    # Directory members are archived without a trailing slash, which is exactly
    # the shape the old restore script rejected.
    assert {"course-materials", "generated-assets", "work-artifacts", "showcase-media"} <= names
    # New /3 manifest: full member list and a digest for every regular file.
    assert "manifest.json" not in manifest["members"]
    assert "platform.db" in manifest["members"]
    assert "course-materials" in manifest["members"]
    assert "course-materials" not in manifest["files"]
    assert "course-materials/payload.bin" in manifest["files"]
    assert manifest["files"]["platform.db"] == manifest["database"]["sha256"]

    destination = tmp_path / "restored"
    restore_platform(archive_path, destination)

    for directory_name in ("course-materials", "generated-assets", "work-artifacts", "showcase-media"):
        assert (destination / directory_name / "payload.bin").read_bytes() == directory_name.encode()
    for file_name in ("deployments", "work-interactions", "learning"):
        assert (destination / file_name).is_file()
    assert _sha256(destination / "platform.db") == manifest["database"]["sha256"]
    restored_key = destination / "platform.db.provider-key"
    assert restored_key.read_bytes() == key
    assert not (destination / "provider-encryption.key").exists()
    assert not (destination / "manifest.json").exists()


def test_backup_manifest_records_every_member_and_file_digest(tmp_path, monkeypatch) -> None:
    """The manifest must be a faithful, verifiable index of the whole tar."""

    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    data_dir = tmp_path / "data"
    _seed_data_dir(data_dir)

    archive_path = backup_platform(data_dir, tmp_path / "backups", keep=7)

    with tarfile.open(archive_path) as archive:
        manifest = json.loads(archive.extractfile("manifest.json").read())
        actual_members: set[str] = set()
        actual_files: dict[str, str] = {}
        for member in archive.getmembers():
            if member.name == "manifest.json":
                continue
            actual_members.add(member.name)
            if member.isfile():
                actual_files[member.name] = hashlib.sha256(archive.extractfile(member).read()).hexdigest()
    assert manifest["format"] == VERIFIABLE_FORMAT
    assert set(manifest["members"]) == actual_members
    assert "manifest.json" not in manifest["members"]
    assert manifest["files"] == actual_files
    assert manifest["files"]["platform.db"] == manifest["database"]["sha256"]
    assert manifest["files"]["course-materials/payload.bin"] == hashlib.sha256(b"course-materials").hexdigest()
    assert "course-materials" not in manifest["files"]


def test_backup_skips_missing_roots_and_records_them(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    with sqlite3.connect(data_dir / "platform.db") as connection:
        connection.execute("create table sample (value text)")

    archive_path = backup_platform(data_dir, tmp_path / "backups", keep=7)

    with tarfile.open(archive_path) as archive:
        manifest = json.loads(archive.extractfile("manifest.json").read())
    assert manifest["keyIncluded"] is False
    assert set(manifest["missing"]) == {"course-materials", "generated-assets", "work-artifacts", "showcase-media", "deployments", "work-interactions", "learning"}
    # No keys were archived, so the self-check says so instead of silently vanishing.
    assert manifest["providerKeyCheck"] == "skipped (no archived keys)"
    assert set(manifest["members"]) == {"platform.db"} | set(manifest["files"])


def test_backup_never_fails_because_the_key_self_check_does_not_know_the_schema(tmp_path, monkeypatch) -> None:
    """A diagnostic must not take the backup down with it."""

    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    with sqlite3.connect(data_dir / "platform.db") as connection:
        connection.execute("create table model_providers (provider_id text primary key)")
        connection.execute("insert into model_providers values ('platform-deepseek-text')")
    (data_dir / "platform.db.provider-key").write_bytes(Fernet.generate_key())

    archive_path = backup_platform(data_dir, tmp_path / "backups", keep=7)

    with tarfile.open(archive_path) as archive:
        manifest = json.loads(archive.extractfile("manifest.json").read())
        assert "platform.db" in archive.getnames()
    assert manifest["providerKeyCheck"] == "skipped (no encrypted_api_key column)"
    assert manifest["keyIncluded"] is True


def test_restore_rejects_members_outside_the_storage_roots(tmp_path) -> None:
    archive_path = _write_archive(
        tmp_path / "unknown.tar.gz",
        {"platform.db": b"database", "secret.txt": b"leak"},
    )
    destination = tmp_path / "restored"

    with pytest.raises(ValueError, match="unexpected file"):
        restore_platform(archive_path, destination)

    assert not destination.exists()


def test_restore_rejects_symlink_members(tmp_path) -> None:
    archive_path = tmp_path / "symlink.tar.gz"
    with tarfile.open(archive_path, "w:gz") as archive:
        payload = tmp_path / "platform.db"
        payload.write_bytes(b"database")
        archive.add(payload, arcname="platform.db")
        info = tarfile.TarInfo("course-materials/escape")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        archive.addfile(info)

    with pytest.raises(ValueError, match="link member"):
        restore_platform(archive_path, tmp_path / "restored")


@pytest.mark.parametrize("member_name", ["../evil", "/absolute", "course-materials/../../escape"])
def test_restore_rejects_unsafe_paths(tmp_path, member_name: str) -> None:
    archive_path = _write_archive(tmp_path / "unsafe.tar.gz", {"platform.db": b"database", member_name: b"boom"})

    with pytest.raises(ValueError, match="unsafe path"):
        restore_platform(archive_path, tmp_path / "restored")


def test_restore_aborts_on_manifest_checksum_mismatch_without_writing(tmp_path) -> None:
    members = {"platform.db": b"tampered-database"}
    manifest = _verifiable_manifest(members)
    manifest["database"]["sha256"] = "0" * 64
    archive_path = _write_archive(tmp_path / "tampered.tar.gz", members, manifest=manifest)
    destination = tmp_path / "restored"

    with pytest.raises(ValueError, match="integrity check failed"):
        restore_platform(archive_path, destination)

    assert not destination.exists()


def test_restore_refuses_a_non_empty_destination_without_force(tmp_path) -> None:
    archive_path = _write_archive(tmp_path / "backup.tar.gz", {"platform.db": b"database"})
    destination = tmp_path / "restored"
    destination.mkdir()
    (destination / "keep.txt").write_text("existing")

    with pytest.raises(FileExistsError, match="not empty"):
        restore_platform(archive_path, destination)

    assert (destination / "keep.txt").read_text() == "existing"
    assert not (destination / "platform.db").exists()

    restore_platform(archive_path, destination, force=True)

    assert (destination / "platform.db").read_bytes() == b"database"


def test_restore_places_extra_keys_beside_the_primary_one(tmp_path) -> None:
    archive_path = _write_archive(
        tmp_path / "keys.tar.gz",
        {"platform.db": b"database", "provider-encryption.key": b"primary", "provider-encryption.key.alt": b"secondary"},
    )
    destination = tmp_path / "restored"

    restore_platform(archive_path, destination)

    assert (destination / "platform.db.provider-key").read_bytes() == b"primary"
    assert (destination / "platform.db.provider-key.alt.1").read_bytes() == b"secondary"


def test_restore_places_the_environment_key_as_an_alternate(tmp_path, capsys) -> None:
    archive_path = _write_archive(
        tmp_path / "keys.tar.gz",
        {"platform.db": b"database", "provider-encryption.key": b"primary", "provider-encryption.key.env": b"environment"},
    )
    destination = tmp_path / "restored"

    restore_platform(archive_path, destination)

    assert (destination / "platform.db.provider-key").read_bytes() == b"primary"
    assert (destination / "platform.db.provider-key.alt.1").read_bytes() == b"environment"
    assert "备份中含环境变量钥匙" in capsys.readouterr().out


def test_restore_skips_an_alternate_that_duplicates_the_primary(tmp_path) -> None:
    archive_path = _write_archive(
        tmp_path / "keys.tar.gz",
        {"platform.db": b"database", "provider-encryption.key": b"primary", "provider-encryption.key.env": b"primary"},
    )
    destination = tmp_path / "restored"

    restore_platform(archive_path, destination)

    assert (destination / "platform.db.provider-key").read_bytes() == b"primary"
    assert not (destination / "platform.db.provider-key.alt.1").exists()
    assert not list(destination.glob("provider-encryption.key*"))


def test_backup_and_restore_round_trip_the_environment_key(tmp_path, monkeypatch, capsys) -> None:
    """The seam test: backup writes .env, restore must consume it - end to end."""

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    with sqlite3.connect(data_dir / "platform.db") as connection:
        connection.execute("create table sample (value text)")
    file_key = Fernet.generate_key()
    environment_key = Fernet.generate_key()
    (data_dir / "platform.db.provider-key").write_bytes(file_key)
    monkeypatch.setenv("PROVIDER_ENCRYPTION_KEY", environment_key.decode())

    archive_path = backup_platform(data_dir, tmp_path / "backups", keep=7)
    with tarfile.open(archive_path) as archive:
        names = set(archive.getnames())
    assert {"provider-encryption.key", "provider-encryption.key.env"} <= names

    destination = tmp_path / "restored"
    restore_platform(archive_path, destination)

    assert (destination / "platform.db.provider-key").read_bytes() == file_key
    assert (destination / "platform.db.provider-key.alt.1").read_bytes() == environment_key
    assert "备份中含环境变量钥匙" in capsys.readouterr().out


# --- E5: the checksum must never be silently skippable -----------------------


def test_restore_rejects_a_manifest_without_a_database_checksum(tmp_path) -> None:
    """E5 regression: deleting database.sha256 used to log a note and proceed."""

    members = {"platform.db": b"database"}
    manifest = _verifiable_manifest(members)
    del manifest["database"]["sha256"]
    archive_path = _write_archive(tmp_path / "no-checksum.tar.gz", members, manifest=manifest)
    destination = tmp_path / "restored"

    with pytest.raises(ValueError, match="sha256"):
        restore_platform(archive_path, destination)

    assert not destination.exists()


def test_restore_rejects_a_malformed_database_checksum(tmp_path) -> None:
    members = {"platform.db": b"database"}
    manifest = _verifiable_manifest(members)
    manifest["database"]["sha256"] = "NOT-A-64-CHAR-LOWERCASE-HEX"
    archive_path = _write_archive(tmp_path / "bad-checksum.tar.gz", members, manifest=manifest)
    destination = tmp_path / "restored"

    with pytest.raises(ValueError, match="sha256"):
        restore_platform(archive_path, destination)

    assert not destination.exists()


# --- E6: manifests and the actual member set must be reconciled -------------


def test_restore_rejects_an_undeclared_member_inside_an_allowed_root(tmp_path) -> None:
    """E6 regression: path whitelisting alone let a forged file be restored."""

    declared = {"platform.db": b"database", "course-materials/legit.txt": b"legit"}
    manifest = _verifiable_manifest(declared)
    tampered = dict(declared)
    tampered["course-materials/pwned-in-root.txt"] = b"pwned"
    archive_path = _write_archive(tmp_path / "injected.tar.gz", tampered, manifest=manifest)
    destination = tmp_path / "restored"

    with pytest.raises(ValueError, match="pwned-in-root.txt"):
        restore_platform(archive_path, destination)

    assert not destination.exists()


def test_restore_rejects_a_declared_member_whose_bytes_were_changed(tmp_path) -> None:
    declared = {"platform.db": b"database", "course-materials/notes.txt": b"original"}
    manifest = _verifiable_manifest(declared)
    tampered = dict(declared)
    tampered["course-materials/notes.txt"] = b"tampered"
    archive_path = _write_archive(tmp_path / "changed.tar.gz", tampered, manifest=manifest)
    destination = tmp_path / "restored"

    with pytest.raises(ValueError, match="integrity check failed"):
        restore_platform(archive_path, destination)

    assert not destination.exists()


def test_restore_rejects_a_missing_declared_member(tmp_path) -> None:
    declared = {"platform.db": b"database", "course-materials/notes.txt": b"original"}
    manifest = _verifiable_manifest(declared)
    archive_path = _write_archive(
        tmp_path / "missing.tar.gz",
        {"platform.db": b"database"},
        manifest=manifest,
    )
    destination = tmp_path / "restored"

    with pytest.raises(ValueError, match="缺少"):
        restore_platform(archive_path, destination)

    assert not destination.exists()


# --- old-format packages: refused by default, explicit opt-in only ----------


def test_restore_rejects_a_legacy_archive_without_a_manifest_by_default(tmp_path) -> None:
    archive_path = _write_archive(
        tmp_path / "legacy.tar.gz",
        {"platform.db": b"legacy-database"},
        directories=("course-materials",),
        legacy=True,
    )
    destination = tmp_path / "restored"

    with pytest.raises(ValueError, match="--allow-unverified"):
        restore_platform(archive_path, destination)

    assert not destination.exists()


def test_restore_allows_a_legacy_archive_with_allow_unverified(tmp_path, capsys) -> None:
    archive_path = _write_archive(
        tmp_path / "legacy.tar.gz",
        {"platform.db": b"legacy-database"},
        directories=("course-materials",),
        legacy=True,
    )
    destination = tmp_path / "restored"

    result = restore_platform(archive_path, destination, allow_unverified=True)
    output = capsys.readouterr().out

    assert (destination / "platform.db").read_bytes() == b"legacy-database"
    assert (destination / "course-materials").is_dir()
    assert "未做完整性校验" in output
    assert "--allow-unverified" in output
    assert "警告" in output
    assert result["allowUnverified"] is True


def test_restore_rejects_an_old_format_manifest_by_default(tmp_path) -> None:
    members = {"platform.db": b"legacy"}
    manifest = {
        "format": "platform-backup/2",
        "database": {"sha256": hashlib.sha256(b"legacy").hexdigest(), "bytes": 6, "objects": 1},
        "entries": {},
    }
    archive_path = _write_archive(tmp_path / "old-format.tar.gz", members, manifest=manifest)
    destination = tmp_path / "restored"

    with pytest.raises(ValueError, match="--allow-unverified"):
        restore_platform(archive_path, destination)

    assert not destination.exists()


def test_restore_rejects_a_new_format_manifest_without_member_records(tmp_path) -> None:
    members = {"platform.db": b"database"}
    manifest = {
        "format": VERIFIABLE_FORMAT,
        "database": {"sha256": hashlib.sha256(b"database").hexdigest(), "bytes": 8, "objects": 1},
        "entries": {},
    }
    archive_path = _write_archive(tmp_path / "no-records.tar.gz", members, manifest=manifest)
    destination = tmp_path / "restored"

    with pytest.raises(ValueError, match="--allow-unverified"):
        restore_platform(archive_path, destination)

    assert not destination.exists()


def test_restore_allows_an_old_format_manifest_with_allow_unverified(tmp_path, capsys) -> None:
    members = {"platform.db": b"legacy"}
    manifest = {"format": "platform-backup/2", "entries": {}}
    archive_path = _write_archive(tmp_path / "old-format.tar.gz", members, manifest=manifest)
    destination = tmp_path / "restored"

    restore_platform(archive_path, destination, allow_unverified=True)

    assert (destination / "platform.db").read_bytes() == b"legacy"
    assert "警告" in capsys.readouterr().out


# --- duplicate non-primary keys ---------------------------------------------


def test_restore_deduplicates_identical_non_primary_keys(tmp_path) -> None:
    """The redundant key must not land: seen covers all placed keys, not just the primary."""

    members = {
        "platform.db": b"database",
        "provider-encryption.key": b"primary",
        "provider-encryption.key.env": b"secondary",
        "provider-encryption.key.alt.1": b"secondary",
    }
    archive_path = _write_archive(tmp_path / "duplicate-keys.tar.gz", members)
    destination = tmp_path / "restored"

    restore_platform(archive_path, destination)

    placed = sorted(path.name for path in destination.iterdir() if path.name.startswith("platform.db.provider-key"))
    assert placed == ["platform.db.provider-key", "platform.db.provider-key.alt.1"]
    # 只落 1 把备用钥匙：重复的那把不得新增一个 .alt.2，也不得留下原始成员名。
    assert len(placed) - 1 == 1
    assert (destination / "platform.db.provider-key.alt.1").read_bytes() == b"secondary"
    assert not list(destination.glob("provider-encryption.key*"))


# --- CLI wiring of --allow-unverified ---------------------------------------


def test_restore_cli_rejects_a_legacy_archive_without_the_flag(tmp_path, monkeypatch) -> None:
    archive_path = _write_archive(tmp_path / "legacy.tar.gz", {"platform.db": b"legacy-database"}, legacy=True)
    destination = tmp_path / "restored"
    monkeypatch.setattr(sys, "argv", ["restore_platform.py", "--archive", str(archive_path), "--data-dir", str(destination)])

    with pytest.raises(SystemExit, match="--allow-unverified"):
        restore_main()

    assert not destination.exists()


def test_restore_cli_passes_allow_unverified(tmp_path, monkeypatch) -> None:
    archive_path = _write_archive(tmp_path / "legacy.tar.gz", {"platform.db": b"legacy-database"}, legacy=True)
    destination = tmp_path / "restored"
    monkeypatch.setattr(
        sys,
        "argv",
        ["restore_platform.py", "--archive", str(archive_path), "--data-dir", str(destination), "--allow-unverified"],
    )

    restore_main()

    assert (destination / "platform.db").read_bytes() == b"legacy-database"
