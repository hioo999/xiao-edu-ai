import json
import sqlite3
import tarfile
from pathlib import Path

from cryptography.fernet import Fernet

from scripts.backup_platform import backup_platform
from scripts.preflight_platform import check_environment


def build_data_dir(data_dir: Path) -> None:
    """A data directory shaped like production: 4 blob dirs + 3 SQLite files."""

    data_dir.mkdir()
    with sqlite3.connect(data_dir / "platform.db") as connection:
        connection.execute("create table sample (value text)")
        connection.execute("insert into sample values ('saved')")
    for directory_name in ("course-materials", "generated-assets", "work-artifacts", "showcase-media"):
        directory = data_dir / directory_name
        directory.mkdir()
        (directory / f"{directory_name}.payload").write_bytes(directory_name.encode())
    # deployments / work-interactions / learning keep their SQLite database *at*
    # the storage path itself, so they are files rather than directories.
    for file_name in ("deployments", "work-interactions", "learning"):
        with sqlite3.connect(data_dir / file_name) as connection:
            connection.execute("create table sample (value text)")
            connection.execute("insert into sample values (?)", (file_name,))


def expected_members(data_dir: Path) -> set[str]:
    expected = {"platform.db", "manifest.json"}
    for entry in sorted(data_dir.iterdir()):
        if entry.name == "platform.db" or entry.name.startswith("platform.db.") or entry.name.endswith(".key"):
            continue
        expected.add(entry.name)
        if entry.is_dir():
            for child in entry.rglob("*"):
                expected.add(f"{entry.name}/{child.relative_to(entry).as_posix()}")
    return expected


def test_backup_contains_database_courses_and_generated_assets(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    data_dir = tmp_path / "data"
    build_data_dir(data_dir)

    archive_path = backup_platform(data_dir, tmp_path / "backups", keep=7)

    with tarfile.open(archive_path) as archive:
        names = set(archive.getnames())
    assert {"platform.db", "manifest.json"} <= names
    # Bidirectional: nothing missing from the archive, nothing invented in it.
    # Because the expectation is derived from the data directory, adding another
    # storage root to the script only needs the fixture to grow with it.
    assert names == expected_members(data_dir)


def test_backup_does_not_invent_a_root_that_does_not_exist(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    with sqlite3.connect(data_dir / "platform.db") as connection:
        connection.execute("create table sample (value text)")

    archive_path = backup_platform(data_dir, tmp_path / "backups", keep=7)

    with tarfile.open(archive_path) as archive:
        names = set(archive.getnames())
        manifest = json.loads(archive.extractfile("manifest.json").read())
    assert "learning" not in names
    assert "learning" in manifest["missing"]
    assert "work-artifacts" in manifest["missing"]


def test_backup_snapshots_live_sqlite_files_instead_of_copying_bytes(tmp_path, monkeypatch) -> None:
    """A WAL database keeps uncheckpointed rows outside the main file.

    Copying the file byte by byte would silently lose them; the backup API must
    capture the committed rows even while the writer stays connected.
    """

    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    with sqlite3.connect(data_dir / "platform.db") as connection:
        connection.execute("create table sample (value text)")

    live_database = sqlite3.connect(data_dir / "learning")
    try:
        live_database.execute("pragma journal_mode=wal")
        live_database.execute("create table rows (value integer)")
        live_database.executemany("insert into rows values (?)", [(number,) for number in range(500)])
        live_database.commit()

        archive_path = backup_platform(data_dir, tmp_path / "backups", keep=7)

        with tarfile.open(archive_path) as archive:
            payload = archive.extractfile("learning").read()
    finally:
        live_database.close()

    restored = tmp_path / "restored-learning"
    restored.write_bytes(payload)
    with sqlite3.connect(restored) as connection:
        assert connection.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert connection.execute("select count(*) from rows").fetchone()[0] == 500


def test_backup_archives_the_environment_key_next_to_the_file_key(tmp_path, monkeypatch) -> None:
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
        assert archive.extractfile("provider-encryption.key").read() == file_key
        assert archive.extractfile("provider-encryption.key.env").read() == environment_key
        manifest = json.loads(archive.extractfile("manifest.json").read())
    assert manifest["keySources"] == ["file", "env"]
    assert manifest["keyIncluded"] is True
    # Only identifying fingerprints, never key material.
    assert [entry["source"] for entry in manifest["keys"]] == ["file", "env"]
    assert all(len(entry["sha256_8"]) == 8 for entry in manifest["keys"])


def test_backup_deduplicates_an_environment_key_that_matches_the_file_key(tmp_path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    with sqlite3.connect(data_dir / "platform.db") as connection:
        connection.execute("create table sample (value text)")
    shared_key = Fernet.generate_key()
    (data_dir / "platform.db.provider-key").write_bytes(shared_key)
    monkeypatch.setenv("PROVIDER_ENCRYPTION_KEY", shared_key.decode())

    archive_path = backup_platform(data_dir, tmp_path / "backups", keep=7)

    with tarfile.open(archive_path) as archive:
        names = set(archive.getnames())
        manifest = json.loads(archive.extractfile("manifest.json").read())
    assert "provider-encryption.key.env" not in names
    assert manifest["keySources"] == ["file"]


def test_backup_warns_when_a_provider_key_cannot_be_opened_by_the_archived_keys(tmp_path, monkeypatch, capsys) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    archived_key = Fernet.generate_key()
    (data_dir / "platform.db.provider-key").write_bytes(archived_key)
    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    with sqlite3.connect(data_dir / "platform.db") as connection:
        connection.execute("create table model_providers (provider_id text primary key, encrypted_api_key text not null)")
        connection.execute("insert into model_providers values (?, ?)", ("platform-deepseek-text", Fernet(archived_key).encrypt(b"sk-readable").decode()))
        connection.execute("insert into model_providers values (?, ?)", ("platform-doubao-image", Fernet(Fernet.generate_key()).encrypt(b"sk-orphan").decode()))

    backup_platform(data_dir, tmp_path / "backups", keep=7)

    stderr = capsys.readouterr().err
    assert "本次备份只归档了 1 把密钥" in stderr
    assert "1 条供应商记录" in stderr


def test_backup_includes_persisted_provider_encryption_key(tmp_path) -> None:
    from scripts.backup_platform import backup_platform
    data_dir = tmp_path / "data"
    output_dir = tmp_path / "backups"
    data_dir.mkdir()
    (data_dir / "platform.db").touch()
    (data_dir / "platform.db.provider-key").write_bytes(b"stable-key")

    archive_path = backup_platform(data_dir, output_dir, 7)

    import tarfile
    with tarfile.open(archive_path, "r:gz") as archive:
        assert "provider-encryption.key" in archive.getnames()


def test_preflight_accepts_a_valid_single_server_configuration(tmp_path) -> None:
    errors, warnings = check_environment(
        {
            "PROVIDER_ENCRYPTION_KEY": "azM6hQeWYBhU6oFFUAhzwSctltmU3TdoQ-lxYj-2OCQ=",
            "PUBLIC_APP_BASE_URL": "https://ai.example.com",
            "CADDY_SITE_ADDRESS": "ai.example.com",
            "PLATFORM_DB_PATH": str(tmp_path / "platform.db"),
            "COURSE_STORAGE_PATH": str(tmp_path / "course-materials"),
            "GENERATED_ASSET_STORAGE_PATH": str(tmp_path / "generated-assets"),
        }
    )

    assert errors == []
    assert warnings == []

