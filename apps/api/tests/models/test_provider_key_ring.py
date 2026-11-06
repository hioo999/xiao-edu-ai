import logging
import sqlite3

import pytest
from cryptography.fernet import Fernet, InvalidToken

from apps.api.app.main import resolve_provider_encryption_keys
from apps.api.app.models.registry import ModelCapability, ModelProvider, ProviderRegistry, SecretVault


def test_vault_decrypts_values_sealed_by_a_secondary_key() -> None:
    primary = Fernet.generate_key()
    rotated_out_primary = Fernet.generate_key()
    sealed_with_old_key = SecretVault(rotated_out_primary).encrypt("sk-old-secret")

    vault = SecretVault([primary, rotated_out_primary])

    assert vault.decrypt(sealed_with_old_key) == "sk-old-secret"


def test_vault_always_encrypts_with_the_first_key() -> None:
    primary = Fernet.generate_key()
    secondary = Fernet.generate_key()

    sealed = SecretVault([primary, secondary]).encrypt("sk-new-secret")

    assert Fernet(primary).decrypt(sealed.encode()).decode() == "sk-new-secret"
    with pytest.raises(InvalidToken):
        Fernet(secondary).decrypt(sealed.encode())


def test_vault_keeps_accepting_a_single_bytes_key() -> None:
    key = Fernet.generate_key()
    vault = SecretVault(key)

    assert vault.key_count == 1
    assert vault.decrypt(vault.encrypt("value")) == "value"


def test_registry_keeps_decrypting_rows_sealed_by_either_key(tmp_path) -> None:
    first_key = Fernet.generate_key()
    second_key = Fernet.generate_key()
    storage_path = tmp_path / "platform.db"
    first = ProviderRegistry(SecretVault(first_key), storage_path=storage_path)
    first.register(ModelProvider("platform-deepseek-text", None, ModelCapability.TEXT, "domestic", 20, "sk-text-secret", provider_kind="deepseek"))
    second = ProviderRegistry(SecretVault(second_key), storage_path=storage_path)
    second.register(ModelProvider("platform-doubao-image", None, ModelCapability.IMAGE, "domestic", 10, "sk-image-secret", provider_kind="doubao"))

    combined = ProviderRegistry(SecretVault([second_key, first_key]), storage_path=storage_path)

    assert combined.unreadable_provider_ids == []
    assert combined.secret_key("platform-deepseek-text") == "sk-text-secret"
    assert combined.secret_key("platform-doubao-image") == "sk-image-secret"


def test_registry_names_every_unreadable_provider_in_the_log(tmp_path, caplog) -> None:
    storage_path = tmp_path / "platform.db"
    seeded = ProviderRegistry(SecretVault(Fernet.generate_key()), storage_path=storage_path)
    seeded.register(ModelProvider("platform-orphan-text", "org-001", ModelCapability.TEXT, "domestic", 10, "sk-orphan"))

    with caplog.at_level(logging.ERROR):
        registry = ProviderRegistry(SecretVault(Fernet.generate_key()), storage_path=storage_path)

    assert registry.public_providers() == []
    assert registry.unreadable_provider_ids == ["platform-orphan-text"]
    messages = [record.getMessage() for record in caplog.records]
    assert any("platform-orphan-text" in message for message in messages)
    assert any("1 个模型供应商的 API Key 无法解密" in message for message in messages)


def test_stored_provider_count_does_not_need_a_table(tmp_path) -> None:
    database_path = tmp_path / "platform.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute("create table sample (value text)")

    assert ProviderRegistry.stored_provider_count(database_path) == 0
    assert ProviderRegistry.stored_provider_count(tmp_path / "missing.db") == 0

    storage_path = tmp_path / "providers.db"
    registry = ProviderRegistry(SecretVault(Fernet.generate_key()), storage_path=storage_path)
    registry.register(ModelProvider("platform-text", None, ModelCapability.TEXT, "domestic", 10, "sk-secret"))

    assert ProviderRegistry.stored_provider_count(storage_path) == 1


def _clear_key_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("PROVIDER_ENCRYPTION_KEY", "PROVIDER_ENCRYPTION_KEY_FILE"):
        monkeypatch.delenv(name, raising=False)


def test_key_resolution_prefers_the_environment_then_the_files(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_key_environment(monkeypatch)
    database_path = tmp_path / "platform.db"
    environment_key = Fernet.generate_key()
    explicit_file_key = Fernet.generate_key()
    adjacent_key = Fernet.generate_key()
    explicit_key_path = tmp_path / "explicit.key"
    explicit_key_path.write_bytes(explicit_file_key)
    (tmp_path / "platform.db.provider-key").write_bytes(adjacent_key)
    monkeypatch.setenv("PLATFORM_DB_PATH", str(database_path))
    monkeypatch.setenv("PROVIDER_ENCRYPTION_KEY", environment_key.decode())
    monkeypatch.setenv("PROVIDER_ENCRYPTION_KEY_FILE", str(explicit_key_path))

    keys = resolve_provider_encryption_keys()

    assert keys == [environment_key, explicit_file_key, adjacent_key]


def test_key_resolution_deduplicates_the_same_key(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_key_environment(monkeypatch)
    shared_key = Fernet.generate_key()
    monkeypatch.setenv("PLATFORM_DB_PATH", str(tmp_path / "platform.db"))
    monkeypatch.setenv("PROVIDER_ENCRYPTION_KEY", shared_key.decode())
    (tmp_path / "platform.db.provider-key").write_bytes(shared_key)

    assert resolve_provider_encryption_keys() == [shared_key]


def test_key_resolution_reads_alternates_a_restore_placed_beside_the_primary(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_key_environment(monkeypatch)
    monkeypatch.setenv("PLATFORM_DB_PATH", str(tmp_path / "platform.db"))
    primary = Fernet.generate_key()
    first_alternate = Fernet.generate_key()
    second_alternate = Fernet.generate_key()
    (tmp_path / "platform.db.provider-key").write_bytes(primary)
    (tmp_path / "platform.db.provider-key.alt.1").write_bytes(first_alternate)
    (tmp_path / "platform.db.provider-key.alt.2").write_bytes(second_alternate)

    assert resolve_provider_encryption_keys() == [primary, first_alternate, second_alternate]


def test_key_resolution_uses_a_lone_alternate_without_inventing_a_primary(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_key_environment(monkeypatch)
    monkeypatch.setenv("PLATFORM_DB_PATH", str(tmp_path / "platform.db"))
    alternate = Fernet.generate_key()
    (tmp_path / "platform.db.provider-key.alt.1").write_bytes(alternate)

    assert resolve_provider_encryption_keys() == [alternate]
    assert not (tmp_path / "platform.db.provider-key").exists()


def test_key_resolution_deduplicates_an_alternate_that_matches_the_primary(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_key_environment(monkeypatch)
    monkeypatch.setenv("PLATFORM_DB_PATH", str(tmp_path / "platform.db"))
    primary = Fernet.generate_key()
    (tmp_path / "platform.db.provider-key").write_bytes(primary)
    (tmp_path / "platform.db.provider-key.alt.1").write_bytes(primary)

    assert resolve_provider_encryption_keys() == [primary]


def test_key_resolution_refuses_to_generate_a_primary_when_only_junk_alternates_exist(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_key_environment(monkeypatch)
    monkeypatch.setenv("PLATFORM_DB_PATH", str(tmp_path / "platform.db"))
    (tmp_path / "platform.db.provider-key.alt.1").write_bytes(b"not-a-fernet-key")

    with pytest.raises(RuntimeError, match="拒绝生成新密钥"):
        resolve_provider_encryption_keys()

    assert not (tmp_path / "platform.db.provider-key").exists()


def test_missing_key_file_never_overwrites_a_database_that_already_has_providers(tmp_path, monkeypatch: pytest.MonkeyPatch, caplog) -> None:
    _clear_key_environment(monkeypatch)
    database_path = tmp_path / "platform.db"
    registry = ProviderRegistry(SecretVault(Fernet.generate_key()), storage_path=database_path)
    registry.register(ModelProvider("platform-text", None, ModelCapability.TEXT, "domestic", 10, "sk-secret"))
    monkeypatch.setenv("PLATFORM_DB_PATH", str(database_path))

    with caplog.at_level(logging.ERROR):
        keys = resolve_provider_encryption_keys()

    assert len(keys) == 1
    assert not (tmp_path / "platform.db.provider-key").exists()
    messages = [record.getMessage() for record in caplog.records]
    assert any("不会生成新密钥文件" in message for message in messages)


def test_first_installation_still_creates_the_key_file(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_key_environment(monkeypatch)
    database_path = tmp_path / "platform.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute("create table sample (value text)")
    monkeypatch.setenv("PLATFORM_DB_PATH", str(database_path))

    keys = resolve_provider_encryption_keys()

    key_path = tmp_path / "platform.db.provider-key"
    assert key_path.read_bytes() == keys[0]
    assert key_path.stat().st_mode & 0o777 == 0o600
