from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import sys
import tarfile
import tempfile
from typing import BinaryIO


DATABASE_NAME = "platform.db"
KEY_MEMBER = "provider-encryption.key"
ENV_KEY_MEMBER = "provider-encryption.key.env"
MANIFEST_MEMBER = "manifest.json"
DATABASE_KEY_NAME = "platform.db.provider-key"

# Matches backup_platform.BACKUP_FORMAT. A package whose format number is lower
# than this, or that lacks the per-member fields, is an old-format package and is
# refused unless --allow-unverified is given.
FORMAT_PREFIX = "platform-backup/"
MIN_VERIFIABLE_FORMAT = 3
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# Files allowed at the archive root. Everything else must sit inside one of the
# known storage roots below.
ALLOWED_ROOT_FILES = {DATABASE_NAME, KEY_MEMBER, MANIFEST_MEMBER}
# Storage roots, matched by their first path segment. ``getmembers()`` reports a
# directory as bare "course-materials" (no trailing slash), so the segment - not
# a "course-materials/" prefix - is what has to be compared.
ALLOWED_ROOTS = {
    "course-materials",
    "generated-assets",
    "work-artifacts",
    "showcase-media",
    "deployments",
    "work-interactions",
    "learning",
}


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


def _member_root(member_name: str) -> str:
    return PurePosixPath(member_name).parts[0]


def _is_key_member(member_name: str) -> bool:
    """Accepts provider-encryption.key, .env and .alt.N - all three are written by backup."""

    return member_name == KEY_MEMBER or member_name.startswith(f"{KEY_MEMBER}.")


def _validate_member(member: tarfile.TarInfo) -> None:
    """Rejects unsafe paths and anything that is not a regular file or directory."""

    name = member.name
    path = PurePosixPath(name)
    if name.startswith("/") or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"backup contains an unsafe path: {name}")
    if not path.parts:
        raise ValueError(f"backup contains an unexpected file: {name}")
    if member.issym() or member.islnk():
        raise ValueError(f"backup contains a link member, which restore does not accept: {name}")
    if member.ischr() or member.isblk() or member.isfifo():
        raise ValueError(f"backup contains a special file member, which restore does not accept: {name}")
    if not (member.isfile() or member.isdir()):
        raise ValueError(f"backup contains an unsupported member type: {name}")
    if name in ALLOWED_ROOT_FILES or _is_key_member(name):
        return
    if _member_root(name) not in ALLOWED_ROOTS:
        raise ValueError(f"backup contains an unexpected file: {name}")


def _digest_handle(handle: BinaryIO) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: handle.read(1 << 20), b""):
        digest.update(chunk)
    return digest.hexdigest()


def _database_digest(archive: tarfile.TarFile) -> str:
    handle = archive.extractfile(DATABASE_NAME)
    if handle is None:
        raise ValueError("backup is missing platform.db")
    with handle:
        return _digest_handle(handle)


def _read_manifest(archive: tarfile.TarFile) -> dict[str, object] | None:
    try:
        member = archive.getmember(MANIFEST_MEMBER)
    except KeyError:
        return None
    handle = archive.extractfile(member)
    if handle is None:
        return None
    with handle:
        try:
            manifest = json.loads(handle.read().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as invalid:
            raise ValueError(f"backup manifest is not valid JSON: {invalid}") from invalid
    if not isinstance(manifest, dict):
        raise ValueError("backup manifest is not a JSON object")
    return manifest


def _verify_manifest(archive: tarfile.TarFile, manifest: dict[str, object]) -> str:
    """Hard-fails when the database checksum is absent or malformed.

    There is deliberately no "skip" return path: silently passing here was the
    E5 hole where deleting ``database.sha256`` disabled integrity checking.
    Only called for fully verifiable (new-format) packages.
    """

    database = manifest.get("database")
    expected = database.get("sha256") if isinstance(database, dict) else None
    if not isinstance(expected, str) or not SHA256_RE.fullmatch(expected):
        raise ValueError(
            "备份清单缺少有效的 platform.db sha256（应为 64 位小写十六进制），拒绝恢复以避免跳过完整性校验"
        )
    actual = _database_digest(archive)
    if actual != expected:
        raise ValueError(f"backup manifest integrity check failed: platform.db sha256 {actual} != {expected}")
    return "清单校验通过（platform.db sha256 一致）"


def _format_version(value: object) -> int | None:
    if not isinstance(value, str) or not value.startswith(FORMAT_PREFIX):
        return None
    suffix = value[len(FORMAT_PREFIX):]
    return int(suffix) if suffix.isdigit() else None


def _is_verifiable(manifest: dict[str, object] | None) -> bool:
    """Whether the manifest carries the full /3 per-member verification data."""

    if manifest is None:
        return False
    version = _format_version(manifest.get("format"))
    if version is None or version < MIN_VERIFIABLE_FORMAT:
        return False
    members = manifest.get("members")
    files = manifest.get("files")
    if not isinstance(members, list) or not all(isinstance(name, str) for name in members):
        return False
    if not isinstance(files, dict) or not all(isinstance(key, str) and isinstance(value, str) for key, value in files.items()):
        return False
    return True


def _verify_members(archive: tarfile.TarFile, manifest: dict[str, object]) -> str:
    """Reconciles every tar member against the manifest before extraction.

    边界说明：manifest 与数据在同一个 tar 包里，没有外部签名。这套逐成员校验
    能防的是传输损坏、半截包、误合并、粗心篡改；它不防「持有者可写包」的恶意
    篡改 —— 攻击者能同时改 manifest 和数据。别把它当成签名。

    The declared member set must equal the actual member set exactly (this is
    what rejects E6: a forged file inside an allowed root). Every regular file
    must carry a sha256 in ``files`` that matches the bytes in the archive.
    """

    members_value = manifest.get("members")
    files_value = manifest.get("files")
    if not isinstance(members_value, list) or not isinstance(files_value, dict):
        raise ValueError("备份清单的 members/files 字段格式无效，拒绝恢复")

    expected_members: set[str] = set()
    for raw in members_value:
        if not isinstance(raw, str):
            raise ValueError("备份清单的 members 含非字符串项，拒绝恢复")
        name = normalize_member_name(raw)
        if name in expected_members:
            raise ValueError(f"备份清单的 members 含重复项：{name}")
        expected_members.add(name)
    if MANIFEST_MEMBER in expected_members:
        raise ValueError("备份清单不应把 manifest.json 写入 members，拒绝恢复")

    expected_files: dict[str, str] = {}
    for raw_name, raw_digest in files_value.items():
        if not isinstance(raw_name, str) or not isinstance(raw_digest, str):
            raise ValueError("备份清单的 files 字段格式无效，拒绝恢复")
        name = normalize_member_name(raw_name)
        if name in expected_files:
            raise ValueError(f"备份清单的 files 含重复项：{name}")
        if not SHA256_RE.fullmatch(raw_digest):
            raise ValueError(f"备份清单中 {name} 的 sha256 不是 64 位小写十六进制，拒绝恢复")
        expected_files[name] = raw_digest

    actual: dict[str, tarfile.TarInfo] = {}
    manifest_count = 0
    for member in archive.getmembers():
        name = normalize_member_name(member.name)
        if name == MANIFEST_MEMBER:
            manifest_count += 1
            continue
        if name in actual:
            raise ValueError(f"备份含规范化后重复的成员：{name}")
        actual[name] = member
    if manifest_count != 1:
        raise ValueError(f"备份应恰好包含一个 manifest.json，实际 {manifest_count} 个，拒绝恢复")

    extra = sorted(set(actual) - expected_members)
    missing = sorted(expected_members - set(actual))
    if extra or missing:
        raise ValueError(
            f"备份成员与清单不一致：多出 {extra}，缺少 {missing}。拒绝恢复（未声明的成员不得落盘）"
        )

    regular_files = {name for name, member in actual.items() if member.isfile()}
    undeclared = sorted(regular_files - set(expected_files))
    overdeclared = sorted(set(expected_files) - regular_files)
    if undeclared or overdeclared:
        raise ValueError(
            f"备份清单 files 与实际普通文件不一致：未登记摘要 {undeclared}，多余声明 {overdeclared}。拒绝恢复"
        )

    for name, expected_digest in expected_files.items():
        handle = archive.extractfile(actual[name])
        if handle is None:
            raise ValueError(f"无法读取备份成员：{name}，拒绝恢复")
        with handle:
            actual_digest = _digest_handle(handle)
        if actual_digest != expected_digest:
            raise ValueError(
                f"backup manifest integrity check failed: {name} sha256 {actual_digest} != {expected_digest}"
            )
    return f"成员清单校验通过（{len(expected_members)} 个成员，{len(expected_files)} 个文件 sha256 一致）"


def _verify_archive_integrity(
    archive: tarfile.TarFile,
    manifest: dict[str, object] | None,
    allow_unverified: bool,
) -> str:
    """Runs every manifest check; refuses old-format packages by default.

    Old format means: no manifest at all, a format number below
    ``platform-backup/3``, or a manifest without usable ``members``/``files``.
    """

    verifiable_manifest = manifest if _is_verifiable(manifest) else None
    if verifiable_manifest is None:
        if not allow_unverified:
            raise ValueError(
                "该备份是旧格式包（无清单 / 格式版本低于 platform-backup/3 / 缺少 members·files 逐成员校验信息），"
                "默认拒绝恢复。如确需恢复请显式追加 --allow-unverified（将跳过完整性校验）。"
            )
        return "未做完整性校验（旧格式包，已按 --allow-unverified 放行）"
    database_result = _verify_manifest(archive, verifiable_manifest)
    members_result = _verify_members(archive, verifiable_manifest)
    return f"{database_result}；{members_result}"


def _key_sort_key(member_name: str) -> tuple[int, int]:
    if member_name == KEY_MEMBER:
        return (0, 0)
    if member_name == ENV_KEY_MEMBER:
        return (1, 0)
    suffix = member_name.rsplit(".", 1)[-1]
    return (2, int(suffix) if suffix.isdigit() else 0)


def _key_members(archive: tarfile.TarFile) -> list[str]:
    names = [member.name for member in archive.getmembers() if member.isfile() and _is_key_member(member.name)]
    # Primary first, then the environment key, then numbered alternates in
    # numeric order (so .alt.10 does not land before .alt.2).
    return sorted(names, key=_key_sort_key)


def restore_platform(
    archive_path: Path,
    destination: Path,
    *,
    force: bool = False,
    allow_unverified: bool = False,
) -> dict[str, object]:
    """Restores a platform backup into ``destination``.

    Every member is path-validated, the manifest is checked for a usable
    database checksum, and the full member set plus per-file sha256 digests are
    reconciled against the manifest *before* a single byte is written, so a
    tampered archive never leaves a half restored data directory behind.

    边界说明：manifest 与数据在同一个未签名的 tar 包里。这些校验防的是传输损坏、
    半截包、误合并、粗心篡改，不防「持有者可写包」的恶意篡改（他能同时改
    manifest 和数据）。这不是签名，别让下一个人误以为这是签名。
    """

    destination = Path(destination)
    if destination.exists() and any(destination.iterdir()) and not force:
        raise FileExistsError(f"destination {destination} is not empty; pass --force to overwrite it")

    with tarfile.open(archive_path, "r:gz") as archive:
        members = archive.getmembers()
        for member in members:
            _validate_member(member)
        if not any(member.isfile() and member.name == DATABASE_NAME for member in members):
            raise ValueError("backup is missing platform.db")
        manifest = _read_manifest(archive)
        integrity = _verify_archive_integrity(archive, manifest, allow_unverified)
        key_members = _key_members(archive)

        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent) as temporary_directory:
            staging = Path(temporary_directory)
            archive.extractall(staging, filter="data")
            (staging / MANIFEST_MEMBER).unlink(missing_ok=True)
            key_summary, env_key_restored = _place_keys(staging, key_members)
            destination.mkdir(parents=True, exist_ok=True)
            restored: list[str] = []
            for source in sorted(staging.iterdir()):
                target = destination / source.name
                if source.is_dir():
                    shutil.copytree(source, target, dirs_exist_ok=True)
                    restored.append(f"{source.name}/")
                else:
                    shutil.copy2(source, target)
                    restored.append(source.name)

    if allow_unverified:
        print(
            "*** 警告：--allow-unverified 已启用，本次恢复未做清单完整性校验（旧格式/无清单备份）；"
            "请勿用于来源不可信的备份 ***",
            file=sys.stderr,
        )
    print(f"恢复完成：{destination}")
    print(f"  清单：{integrity}")
    if allow_unverified:
        print("*** 警告：已跳过完整性校验（--allow-unverified），包内数据与清单均未校验 ***")
    print(f"  恢复条目：{', '.join(restored)}")
    print(f"  密钥：{key_summary}")
    if env_key_restored:
        print("  提示：备份中含环境变量钥匙，已恢复为 alt 备用钥匙。请确认 .env 的 PROVIDER_ENCRYPTION_KEY 与之同步，或运行 scripts/rekey_providers.py 收敛为单钥匙。")
    return {
        "destination": str(destination),
        "integrity": integrity,
        "restored": restored,
        "keys": key_summary,
        "environmentKeyRestored": env_key_restored,
        "allowUnverified": allow_unverified,
    }


def _place_keys(staging: Path, key_members: list[str]) -> tuple[str, bool]:
    """Renames archive key members to the file names the application reads.

    The first key becomes the primary ``platform.db.provider-key``; every other
    key (environment key included) becomes ``platform.db.provider-key.alt.N`` so
    the key ring can still open rows sealed by it. Keys whose content has
    already been placed are dropped, so a package carrying duplicate keys
    cannot leave an extra redundant key on disk.
    """

    if not key_members:
        return ("备份包内无密钥文件（需通过 PROVIDER_ENCRYPTION_KEY 或备份外的方式提供）", False)
    primary_member = key_members[0]
    primary_content = (staging / primary_member).read_bytes()
    (staging / primary_member).replace(staging / DATABASE_KEY_NAME)
    placed = [DATABASE_KEY_NAME]
    seen: set[bytes] = {primary_content}
    environment_key_restored = primary_member == ENV_KEY_MEMBER
    alternate_index = 0
    skipped = 0
    for member_name in key_members[1:]:
        content = (staging / member_name).read_bytes()
        if content in seen:
            # Skipped members must be removed from staging too, otherwise they
            # are copied to the destination under their original archive name.
            (staging / member_name).unlink()
            skipped += 1
            continue
        seen.add(content)
        alternate_index += 1
        target_name = f"{DATABASE_KEY_NAME}.alt.{alternate_index}"
        (staging / member_name).replace(staging / target_name)
        placed.append(target_name)
        if member_name == ENV_KEY_MEMBER:
            environment_key_restored = True
    summary = f"{primary_member} -> {placed[0]}"
    if len(placed) > 1:
        summary += f"，其余钥匙 -> {', '.join(placed[1:])}"
    if skipped:
        summary += f"（{skipped} 把内容与已放置钥匙重复，已跳过）"
    return (summary, environment_key_restored)


def main() -> None:
    parser = argparse.ArgumentParser(description="Restore a verified AI learning platform backup.")
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--force", action="store_true", help="overwrite a non-empty destination directory")
    parser.add_argument(
        "--allow-unverified",
        action="store_true",
        help="explicitly restore an old-format/unverifiable backup, skipping manifest integrity checks",
    )
    arguments = parser.parse_args()
    try:
        restore_platform(
            arguments.archive,
            arguments.data_dir,
            force=arguments.force,
            allow_unverified=arguments.allow_unverified,
        )
    except (ValueError, FileExistsError) as failure:
        raise SystemExit(f"restore aborted: {failure}")


if __name__ == "__main__":
    main()
