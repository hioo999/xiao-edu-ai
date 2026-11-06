from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys

from cryptography.fernet import Fernet, InvalidToken

from scripts.backup_platform import backup_platform
from apps.api.app.models.keys import collect_provider_encryption_keys


def _decrypt_with(fernets: list[Fernet], encrypted: str) -> tuple[int, str] | None:
    """Returns (1-based key index, plaintext) or None when no key opens the row."""

    for index, fernet in enumerate(fernets, start=1):
        try:
            return index, fernet.decrypt(encrypted.encode()).decode()
        except InvalidToken:
            continue
    return None


def rekey_providers(data_dir: Path, *, apply: bool, backup_dir: Path | None = None) -> int:
    """Re-encrypts every readable provider API key with the primary key.

    Exit codes: 0 all rows readable, 1 some rows unreadable (left untouched),
    2 refusing to run (no keys / backup failed).
    """

    database_path = data_dir / "platform.db"
    if not database_path.is_file():
        print(f"error: {database_path} does not exist", file=sys.stderr)
        return 2
    keys = collect_provider_encryption_keys(database_path)
    if not keys:
        print("error: 没有找到任何可用的模型供应商密钥（env / key 文件 / alt 文件都没有）", file=sys.stderr)
        return 2
    fernets = [Fernet(key) for key in keys]
    primary = fernets[0]

    with sqlite3.connect(f"file:{database_path}?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        table = connection.execute("select 1 from sqlite_master where type = 'table' and name = 'model_providers'").fetchone()
        if table is None:
            print("error: 库中没有 model_providers 表", file=sys.stderr)
            return 2
        rows = connection.execute("select provider_id, encrypted_api_key from model_providers order by provider_id").fetchall()

    plan: list[tuple[str, int, str | None]] = []
    for row in rows:
        opened = _decrypt_with(fernets, row["encrypted_api_key"])
        plan.append((row["provider_id"], opened[0] if opened else 0, opened[1] if opened else None))

    print(f"密钥候选：{len(keys)} 把（第 1 把为 primary，用于写回）")
    print(f"{'provider_id':<32} | {'能被第几把钥匙解开':<18} | 处理后用 primary 加密 | 结果")
    for provider_id, key_index, plaintext in plan:
        readable = key_index > 0
        result = "已重新加密" if (readable and apply) else ("待重新加密" if readable else "无法解密，跳过不动")
        print(f"{provider_id:<32} | {(f'第 {key_index} 把' if readable else '无'):<18} | {'是' if readable else '否':<23} | {result}")

    unreadable = sum(1 for _, key_index, _ in plan if key_index == 0)
    if not apply:
        print(f"dry-run：未修改任何数据。可读 {len(plan) - unreadable} 条，无法解密 {unreadable} 条。加 --apply 才会写回。")
        return 1 if unreadable else 0

    readable_rows = [(provider_id, plaintext) for provider_id, _, plaintext in plan if plaintext is not None]
    if not readable_rows:
        print("error: 没有任何一条可以被当前密钥解开，未做任何修改", file=sys.stderr)
        return 1

    destination = backup_dir or (data_dir.parent / "rekey-backups")
    try:
        archive_path = backup_platform(data_dir, destination, keep=7)
    except Exception as failure:  # noqa: BLE001 - any backup failure must abort the rewrite
        print(f"error: 备份失败，未修改数据库：{failure}", file=sys.stderr)
        return 2
    print(f"写前备份：{archive_path}")

    timestamp = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(database_path) as connection:
        connection.executemany(
            "update model_providers set encrypted_api_key = ? where provider_id = ?",
            [(primary.encrypt(plaintext.encode("utf-8")).decode(), provider_id) for provider_id, plaintext in readable_rows],
        )
    print(f"已用 primary 重新加密 {len(readable_rows)} 条供应商记录（{timestamp}）")
    if unreadable:
        print(f"有 {unreadable} 条无法用任何候选密钥解密，未被修改。", file=sys.stderr)
        return 1
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-encrypt stored model provider API keys with the primary key.")
    parser.add_argument("--data-dir", type=Path, required=True, help="directory holding platform.db")
    parser.add_argument("--apply", action="store_true", help="write the re-encrypted values (default is a dry run)")
    parser.add_argument("--backup-dir", type=Path, default=None, help="where the pre-write backup is written")
    arguments = parser.parse_args()
    raise SystemExit(rekey_providers(arguments.data_dir, apply=arguments.apply, backup_dir=arguments.backup_dir))


if __name__ == "__main__":
    main()
