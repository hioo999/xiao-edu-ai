import sqlite3

import pytest
from cryptography.fernet import Fernet, InvalidToken

from scripts.rekey_providers import rekey_providers


pytestmark = pytest.mark.unit


def _seed_database(data_dir, providers: dict[str, bytes]) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(data_dir / "platform.db") as connection:
        connection.execute("create table model_providers (provider_id text primary key, encrypted_api_key text not null)")
        connection.executemany(
            "insert into model_providers values (?, ?)",
            [(provider_id, Fernet(key).encrypt(b"sk-secret").decode()) for provider_id, key in providers.items()],
        )


def _encrypted_values(data_dir) -> dict[str, str]:
    with sqlite3.connect(data_dir / "platform.db") as connection:
        return dict(connection.execute("select provider_id, encrypted_api_key from model_providers").fetchall())


def _opens_with(ciphertext: str, key: bytes) -> bool:
    try:
        Fernet(key).decrypt(ciphertext.encode())
        return True
    except InvalidToken:
        return False


def test_dry_run_reports_the_key_index_and_leaves_the_database_untouched(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    file_key = Fernet.generate_key()
    environment_key = Fernet.generate_key()
    data_dir = tmp_path / "data"
    _seed_database(data_dir, {"platform-deepseek-text": file_key, "platform-doubao-image": environment_key})
    (data_dir / "platform.db.provider-key").write_bytes(file_key)
    monkeypatch.setenv("PROVIDER_ENCRYPTION_KEY", environment_key.decode())
    before = _encrypted_values(data_dir)

    exit_code = rekey_providers(data_dir, apply=False)

    assert exit_code == 0
    assert _encrypted_values(data_dir) == before
    output = capsys.readouterr().out
    assert "dry-run" in output
    assert "第 1 把" in output
    assert "第 2 把" in output
    assert not (tmp_path / "rekey-backups").exists()


def test_apply_rewrites_every_provider_with_the_primary_key_after_a_backup(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    file_key = Fernet.generate_key()
    environment_key = Fernet.generate_key()
    data_dir = tmp_path / "data"
    _seed_database(data_dir, {"platform-deepseek-text": file_key, "platform-doubao-image": environment_key})
    (data_dir / "platform.db.provider-key").write_bytes(file_key)
    monkeypatch.setenv("PROVIDER_ENCRYPTION_KEY", environment_key.decode())
    backup_dir = tmp_path / "backups"

    exit_code = rekey_providers(data_dir, apply=True, backup_dir=backup_dir)

    assert exit_code == 0
    assert list(backup_dir.glob("platform-backup-*.tar.gz"))
    values = _encrypted_values(data_dir)
    # The environment key is the primary (it wins the candidate order).
    assert _opens_with(values["platform-deepseek-text"], environment_key)
    assert _opens_with(values["platform-doubao-image"], environment_key)
    assert "写前备份" in capsys.readouterr().out


def test_apply_skips_unreadable_rows_and_exits_non_zero(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PROVIDER_ENCRYPTION_KEY", raising=False)
    file_key = Fernet.generate_key()
    data_dir = tmp_path / "data"
    _seed_database(data_dir, {"platform-deepseek-text": file_key, "platform-orphan-image": Fernet.generate_key()})
    (data_dir / "platform.db.provider-key").write_bytes(file_key)
    orphan_before = _encrypted_values(data_dir)["platform-orphan-image"]

    exit_code = rekey_providers(data_dir, apply=True, backup_dir=tmp_path / "backups")

    assert exit_code == 1
    values = _encrypted_values(data_dir)
    assert values["platform-orphan-image"] == orphan_before
    assert _opens_with(values["platform-deepseek-text"], file_key)
