"""Portability of stored work artifacts and showcase media.

The stores used to persist absolute paths, so a backup restored on another
machine (or in another directory) kept reading the old location. These tests
pin the portable contract: only a file name is stored, reads resolve it against
the store root actually in use, and legacy rows that cannot be migrated safely
keep working through an explicit fallback.
"""

from __future__ import annotations

import logging
from pathlib import Path
import shutil
import sqlite3

import pytest

from apps.api.app.projects.artifact_storage import WorkArtifactStore
from apps.api.app.projects.showcase_media import ShowcaseMediaStore


def _rows(database: Path, table: str) -> list[sqlite3.Row]:
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute(f"select * from {table}").fetchall()


def _insert_artifact_row(root: Path, asset_id: str, path: str) -> None:
    with sqlite3.connect(root / "work-artifacts.sqlite3") as connection:
        connection.execute(
            "insert into work_artifacts values (?, ?, ?, ?, ?, ?)",
            (asset_id, "org-001", "legacy.html", "text/html", 9, path),
        )


def _insert_media_row(root: Path, asset_id: str, path: str) -> None:
    with sqlite3.connect(root / "showcase-media.sqlite3") as connection:
        connection.execute(
            "insert into showcase_media values (?, ?, ?, ?, ?, ?, ?)",
            (asset_id, "org-001", "cover", "cover.png", "image/png", 5, path),
        )


ARTIFACT_LOGGER = "apps.api.app.projects.artifact_storage"
MEDIA_LOGGER = "apps.api.app.projects.showcase_media"


# --------------------------------------------------------------------------
# work artifacts
# --------------------------------------------------------------------------


def test_saved_artifact_stores_only_a_file_name(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    store = WorkArtifactStore(root)

    saved = store.save("asset-1", "org-001", "太阳系.html", "text/html", b"<h1>solar</h1>")

    assert "/" not in saved.path and "\\" not in saved.path
    assert str(root) not in saved.path
    stored = _rows(root / "work-artifacts.sqlite3", "work_artifacts")[0]["path"]
    assert stored == saved.path
    assert "/" not in stored and "\\" not in stored
    assert stored.endswith("太阳系.html")
    assert (root / stored).read_bytes() == b"<h1>solar</h1>"


def test_artifact_is_readable_after_the_store_moves_to_another_root(tmp_path: Path) -> None:
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    store_a = WorkArtifactStore(root_a)
    saved = store_a.save("asset-1", "org-001", "solar.html", "text/html", b"<h1>solar</h1>")

    shutil.copytree(root_a, root_b)
    store_b = WorkArtifactStore(root_b)

    moved = store_b.get(saved.asset_id, "org-001")
    assert store_b.read(moved) == b"<h1>solar</h1>"

    # The original directory is gone; the copy must stand on its own.
    shutil.rmtree(root_a)
    assert not (root_a / saved.path).exists()
    assert store_b.read(moved) == b"<h1>solar</h1>"


def test_absolute_legacy_path_is_migrated_to_a_file_name(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    store = WorkArtifactStore(root)
    saved = store.save("asset-1", "org-001", "solar.html", "text/html", b"<h1>solar</h1>")
    legacy_absolute = str(root.resolve() / saved.path)
    _insert_artifact_row(root, "asset-legacy", legacy_absolute)

    reopened = WorkArtifactStore(root)

    migrated = reopened.get("asset-legacy", "org-001")
    assert migrated.path == saved.path
    assert "/" not in migrated.path
    assert reopened.read(migrated) == b"<h1>solar</h1>"
    assert (root / migrated.path).exists()


def test_migration_is_idempotent(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = tmp_path / "artifacts"
    store = WorkArtifactStore(root)
    saved = store.save("asset-1", "org-001", "solar.html", "text/html", b"<h1>solar</h1>")
    _insert_artifact_row(root, "asset-legacy", str(root.resolve() / saved.path))

    with caplog.at_level(logging.INFO, logger=ARTIFACT_LOGGER):
        WorkArtifactStore(root)
    assert "迁移 1 行" in caplog.text
    first = [dict(row) for row in _rows(root / "work-artifacts.sqlite3", "work_artifacts")]

    caplog.clear()
    with caplog.at_level(logging.INFO, logger=ARTIFACT_LOGGER):
        again = WorkArtifactStore(root)

    assert "路径迁移" not in caplog.text
    assert [dict(row) for row in _rows(root / "work-artifacts.sqlite3", "work_artifacts")] == first
    assert again.read(again.get("asset-legacy", "org-001")) == b"<h1>solar</h1>"
    assert (root / saved.path).read_bytes() == b"<h1>solar</h1>"


def test_migration_rechecks_every_construction(tmp_path: Path) -> None:
    """No one-shot flag: a row reverted to an absolute path is fixed again."""
    root = tmp_path / "artifacts"
    store = WorkArtifactStore(root)
    saved = store.save("asset-1", "org-001", "solar.html", "text/html", b"<h1>solar</h1>")
    WorkArtifactStore(root)

    with sqlite3.connect(root / "work-artifacts.sqlite3") as connection:
        connection.execute("update work_artifacts set path = ? where asset_id = ?", (str(root.resolve() / saved.path), saved.asset_id))

    again = WorkArtifactStore(root)
    assert again.get(saved.asset_id, "org-001").path == saved.path


def test_legacy_absolute_path_outside_the_root_is_kept_and_readable(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = tmp_path / "artifacts"
    WorkArtifactStore(root)
    outside = tmp_path / "elsewhere" / "external.html"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"outside")

    _insert_artifact_row(root, "asset-outside", str(outside))
    with caplog.at_level(logging.WARNING, logger=ARTIFACT_LOGGER):
        store = WorkArtifactStore(root)

    # The file is not in the root, so its original path survives the migration...
    assert store.get("asset-outside", "org-001").path == str(outside)
    # ...and is still readable through the fallback, with a warning trail.
    assert store.read(store.get("asset-outside", "org-001")) == b"outside"
    assert "存储目录之外" in caplog.text


def test_missing_file_is_normalised_to_a_file_name(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = tmp_path / "artifacts"
    WorkArtifactStore(root)
    _insert_artifact_row(root, "asset-gone", str(root.resolve() / "gone.html"))

    with caplog.at_level(logging.WARNING, logger=ARTIFACT_LOGGER):
        store = WorkArtifactStore(root)

    assert store.get("asset-gone", "org-001").path == "gone.html"
    assert "文件在存储目录中不存在" in caplog.text
    with pytest.raises(FileNotFoundError):
        store.read(store.get("asset-gone", "org-001"))


def test_missing_file_raises_instead_of_returning_empty_bytes(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    store = WorkArtifactStore(root)
    saved = store.save("asset-1", "org-001", "solar.html", "text/html", b"<h1>solar</h1>")
    (root / saved.path).unlink()

    with pytest.raises(FileNotFoundError):
        store.read(store.get(saved.asset_id, "org-001"))


def test_path_escaping_the_root_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    store = WorkArtifactStore(root)
    _insert_artifact_row(root, "asset-evil", "../../../../etc/passwd")

    with pytest.raises(ValueError):
        store.read(store.get("asset-evil", "org-001"))


def test_traversal_is_rejected_even_when_the_basename_exists_in_the_root(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    store = WorkArtifactStore(root)
    (root / "passwd").write_bytes(b"decoy")
    _insert_artifact_row(root, "asset-evil", "../../../../etc/passwd")

    with pytest.raises(ValueError):
        store.read(store.get("asset-evil", "org-001"))


# --------------------------------------------------------------------------
# showcase media
# --------------------------------------------------------------------------


def test_saved_media_stores_only_a_file_name(tmp_path: Path) -> None:
    root = tmp_path / "media"
    store = ShowcaseMediaStore(root)

    saved = store.save("asset-1", "org-001", "cover", "封面.png", "image/png", b"cover")

    assert "/" not in saved.path and "\\" not in saved.path
    assert str(root) not in saved.path
    stored = _rows(root / "showcase-media.sqlite3", "showcase_media")[0]["path"]
    assert stored == saved.path
    assert stored.endswith("封面.png")
    assert (root / stored).read_bytes() == b"cover"


def test_media_is_readable_after_the_store_moves_to_another_root(tmp_path: Path) -> None:
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    saved = ShowcaseMediaStore(root_a).save("asset-1", "org-001", "cover", "cover.png", "image/png", b"cover")

    shutil.copytree(root_a, root_b)
    store_b = ShowcaseMediaStore(root_b)

    moved = store_b.get(saved.asset_id, "org-001", "cover")
    assert store_b.read(moved) == b"cover"

    shutil.rmtree(root_a)
    assert store_b.read(moved) == b"cover"


def test_media_absolute_legacy_path_is_migrated_to_a_file_name(tmp_path: Path) -> None:
    root = tmp_path / "media"
    store = ShowcaseMediaStore(root)
    saved = store.save("asset-1", "org-001", "cover", "cover.png", "image/png", b"cover")
    _insert_media_row(root, "asset-legacy", str(root.resolve() / saved.path))

    reopened = ShowcaseMediaStore(root)

    migrated = reopened.get("asset-legacy", "org-001", "cover")
    assert migrated.path == saved.path
    assert "/" not in migrated.path
    assert reopened.read(migrated) == b"cover"


def test_media_migration_is_idempotent(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = tmp_path / "media"
    store = ShowcaseMediaStore(root)
    saved = store.save("asset-1", "org-001", "cover", "cover.png", "image/png", b"cover")
    _insert_media_row(root, "asset-legacy", str(root.resolve() / saved.path))

    with caplog.at_level(logging.INFO, logger=MEDIA_LOGGER):
        ShowcaseMediaStore(root)
    assert "迁移 1 行" in caplog.text
    first = [dict(row) for row in _rows(root / "showcase-media.sqlite3", "showcase_media")]

    caplog.clear()
    with caplog.at_level(logging.INFO, logger=MEDIA_LOGGER):
        again = ShowcaseMediaStore(root)

    assert "路径迁移" not in caplog.text
    assert [dict(row) for row in _rows(root / "showcase-media.sqlite3", "showcase_media")] == first
    assert again.read(again.get("asset-legacy", "org-001", "cover")) == b"cover"


def test_media_legacy_absolute_path_outside_the_root_is_kept_and_readable(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = tmp_path / "media"
    ShowcaseMediaStore(root)
    outside = tmp_path / "elsewhere" / "external.png"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"outside")
    _insert_media_row(root, "asset-outside", str(outside))

    with caplog.at_level(logging.WARNING, logger=MEDIA_LOGGER):
        store = ShowcaseMediaStore(root)

    assert store.get("asset-outside", "org-001", "cover").path == str(outside)
    assert store.read(store.get("asset-outside", "org-001", "cover")) == b"outside"
    assert "存储目录之外" in caplog.text


def test_media_missing_file_is_normalised_to_a_file_name(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = tmp_path / "media"
    ShowcaseMediaStore(root)
    _insert_media_row(root, "asset-gone", str(root.resolve() / "gone.png"))

    with caplog.at_level(logging.WARNING, logger=MEDIA_LOGGER):
        store = ShowcaseMediaStore(root)

    assert store.get("asset-gone", "org-001", "cover").path == "gone.png"
    assert "文件在存储目录中不存在" in caplog.text
    with pytest.raises(FileNotFoundError):
        store.read(store.get("asset-gone", "org-001", "cover"))


def test_missing_media_file_raises_instead_of_returning_empty_bytes(tmp_path: Path) -> None:
    root = tmp_path / "media"
    store = ShowcaseMediaStore(root)
    saved = store.save("asset-1", "org-001", "cover", "cover.png", "image/png", b"cover")
    (root / saved.path).unlink()

    with pytest.raises(FileNotFoundError):
        store.read(store.get(saved.asset_id, "org-001", "cover"))


def test_media_path_escaping_the_root_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "media"
    store = ShowcaseMediaStore(root)
    (root / "passwd").write_bytes(b"decoy")
    _insert_media_row(root, "asset-evil", "../../../../etc/passwd")

    with pytest.raises(ValueError):
        store.read(store.get("asset-evil", "org-001", "cover"))


def test_resaving_media_replaces_the_previous_file(tmp_path: Path) -> None:
    root = tmp_path / "media"
    store = ShowcaseMediaStore(root)
    first = store.save("asset-1", "org-001", "cover", "cover.png", "image/png", b"first")
    second = store.save("asset-1", "org-001", "cover", "cover.png", "image/png", b"second")

    assert (root / second.path).read_bytes() == b"second"
    assert not (root / first.path).exists()
    assert store.read(store.get("asset-1", "org-001", "cover")) == b"second"
