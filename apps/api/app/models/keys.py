from __future__ import annotations

import logging
import os
from pathlib import Path

from cryptography.fernet import Fernet

from .registry import ProviderRegistry


logger = logging.getLogger(__name__)


def provider_key_path(database_path: str | Path | None = None) -> Path | None:
    """Path of the key file written by the first installation."""

    if database_path is None:
        database_path = os.getenv("PLATFORM_DB_PATH")
    return Path(f"{database_path}.provider-key") if database_path else None


def collect_provider_encryption_keys(database_path: str | Path | None = None) -> list[bytes]:
    """Reads every configured key, most authoritative first, without writing anything.

    Order: ``PROVIDER_ENCRYPTION_KEY`` -> ``PROVIDER_ENCRYPTION_KEY_FILE`` ->
    ``{db}.provider-key`` -> ``{db}.provider-key.alt.*`` (sorted by name). The
    ring matters because one deployment can legitimately hold several keys: the
    environment variable and the key file left by the first installation are
    usually different, and restore places recovered extras as ``.alt.N``.
    """

    key_path = provider_key_path(database_path)
    candidates: list[tuple[str, bytes]] = []

    environment_key = os.getenv("PROVIDER_ENCRYPTION_KEY")
    if environment_key:
        candidates.append(("PROVIDER_ENCRYPTION_KEY", environment_key.encode().strip()))
    configured_key_path = os.getenv("PROVIDER_ENCRYPTION_KEY_FILE")
    file_candidates: list[tuple[str, str]] = []
    if configured_key_path:
        file_candidates.append(("PROVIDER_ENCRYPTION_KEY_FILE", configured_key_path))
    if key_path is not None:
        file_candidates.append((str(key_path), str(key_path)))
        for alternate in sorted(key_path.parent.glob(f"{key_path.name}.alt.*")):
            file_candidates.append((str(alternate), str(alternate)))
    for source, candidate_path in file_candidates:
        try:
            content = Path(candidate_path).read_bytes().strip()
        except OSError:
            continue
        if content:
            candidates.append((source, content))

    keys: list[bytes] = []
    for source, candidate in candidates:
        try:
            Fernet(candidate)
        except (TypeError, ValueError):
            logger.error("模型供应商加密密钥无效，已忽略（来源：%s）：不是合法的 Fernet 密钥", source)
            continue
        if candidate not in keys:
            keys.append(candidate)
    return keys


def resolve_provider_encryption_keys(database_path: str | Path | None = None) -> list[bytes]:
    """Returns the key ring, generating a first-install key only when it is safe.

    The first key is the primary one used for new encryptions.
    """

    if database_path is None:
        database_path = os.getenv("PLATFORM_DB_PATH")
    keys = collect_provider_encryption_keys(database_path)
    if keys:
        return keys

    key_path = provider_key_path(database_path)
    if key_path is not None and any(key_path.parent.glob(f"{key_path.name}.alt.*")):
        # A restore that lost the primary key but kept the alternates must not be
        # papered over with a brand new primary: the result looks half healthy
        # (some providers appear) while the rest stay unreadable forever.
        raise RuntimeError(
            f"检测到备用密钥文件但主密钥缺失（{key_path}），拒绝生成新密钥以免覆盖。"
            f"下一步：请从备份包中恢复 {key_path}；或运行 scripts/rekey_providers.py --data-dir {key_path.parent} 查看哪些供应商的 Key 仍可解密。"
        )

    stored_providers = ProviderRegistry.stored_provider_count(database_path)
    if stored_providers:
        # Never write a fresh key here: it would replace the only key able to
        # decrypt existing rows and make the correct key unrecoverable.
        logger.error(
            "模型供应商密钥文件缺失（%s），且库中已有 %d 个供应商的加密 Key。为避免覆盖正确密钥，本次不会生成新密钥文件；这些供应商将不可用。请从备份恢复 %s。",
            key_path,
            stored_providers,
            key_path,
        )
        return [Fernet.generate_key()]
    if key_path is None:
        return [Fernet.generate_key()]
    generated = Fernet.generate_key()
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_bytes(generated)
    os.chmod(key_path, 0o600)
    return [generated]
