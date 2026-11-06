"""Guards that keep both test trees isolated from the real ``var/`` stores.

``apps/api/tests/conftest.py`` and ``tests/conftest.py`` each maintain their own
list of storage paths, so the two lists drift silently: a path added to one and
forgotten in the other means that whole tree writes into the developer's real
data directory. This test compares the two lists directly.
"""

from __future__ import annotations

from pathlib import Path
import re


PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFTESTS = (PROJECT_ROOT / "apps" / "api" / "tests" / "conftest.py", PROJECT_ROOT / "tests" / "conftest.py")

ISOLATED_STORAGE_PATHS = {
    "PLATFORM_DB_PATH",
    "COURSE_STORAGE_PATH",
    "GENERATED_ASSET_STORAGE_PATH",
    "WORK_ARTIFACT_STORAGE_PATH",
    "SHOWCASE_MEDIA_STORAGE_PATH",
    "DEPLOYMENT_STORAGE_PATH",
    "WORK_INTERACTION_STORAGE_PATH",
    "LEARNING_STORAGE_PATH",
}


def _isolated_paths(conftest: Path) -> set[str]:
    text = conftest.read_text(encoding="utf-8")
    return set(re.findall(r'monkeypatch\.setenv\(\s*"([A-Z_]+)"', text))


def test_both_test_trees_isolate_the_same_storage_paths() -> None:
    isolated = {conftest: _isolated_paths(conftest) for conftest in CONFTESTS}

    for conftest, names in isolated.items():
        assert names == ISOLATED_STORAGE_PATHS, (
            f"{conftest.relative_to(PROJECT_ROOT)} 与约定不一致："
            f"缺少 {sorted(ISOLATED_STORAGE_PATHS - names)}，多出 {sorted(names - ISOLATED_STORAGE_PATHS)}"
        )
