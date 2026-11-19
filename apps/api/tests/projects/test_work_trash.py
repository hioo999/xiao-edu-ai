"""Trash, restore and irreversible purge of creative works.

The contract under test: ``DELETE /works/{id}`` only moves a work to the trash,
every read path stops resolving it immediately, ``POST /works/{id}/restore``
brings it back losslessly, and ``DELETE /works/{id}/purge`` is the only
operation that removes the artifacts and the related rows.
"""

import io
import json
import os
import sqlite3
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.main import create_app
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.deployments import DeploymentService
from apps.api.app.projects.interactions import WorkInteractionStore
from apps.api.app.projects.showcase_media import ShowcaseMediaStore
from apps.api.app.sharing.links import ShareLinkService


USERS = {
    "admin": UserRecord("admin-001", "org-001", "organization_admin", hash_password("password")),
    "root": UserRecord("root-001", "org-001", "platform_admin", hash_password("password")),
    "teacher": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
    "student": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
    "viewer": UserRecord("student-002", "org-001", "student", hash_password("password")),
    "outsider": UserRecord("admin-002", "org-002", "organization_admin", hash_password("password")),
}


def classroom_manager() -> AssistanceManager:
    manager = AssistanceManager()
    manager.create("class-001", "org-001").teachers = {"teacher-001"}
    manager.open("class-001")
    return manager


def build(tmp_path: Path, monkeypatch) -> tuple[TestClient, CreativeAssetCatalog, ShareLinkService, dict[str, dict[str, str]]]:
    """Test client with isolated artifact / media / deployment / share storage."""
    monkeypatch.setenv("SHOWCASE_MEDIA_STORAGE_PATH", str(tmp_path / "showcase-media"))
    auth = AuthService(users=dict(USERS))
    catalog = CreativeAssetCatalog(tmp_path / "assets.sqlite3")
    links = ShareLinkService(tmp_path / "shares.sqlite3")
    client = TestClient(create_app(
        auth_service=auth,
        creative_asset_catalog=catalog,
        share_link_service=links,
        assistance_manager=classroom_manager(),
    ))
    headers = {}
    for name in USERS:
        path = "/auth/admin/login" if name in {"admin", "root", "outsider"} else "/auth/login"
        token = client.post(path, json={"username": name, "password": "password"}).json()["accessToken"]
        headers[name] = {"Authorization": f"Bearer {token}"}
    return client, catalog, links, headers


def approved_work(catalog: CreativeAssetCatalog, *, owner: str = "student-001", organization: str = "org-001", title: str = "星空网页"):
    asset = catalog.create(project_id=f"project-{title}", organization_id=organization, owner_user_id=owner, kind="webpage", title=title, preview_url="", prompt=title)
    return catalog._review(asset.asset_id, organization, "approved", False)


def zip_package() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("index.html", "<h1>hi</h1>")
        archive.writestr("package.json", json.dumps({"dependencies": {"react": "^18.0.0"}}))
    return buffer.getvalue()


def test_trashed_work_disappears_from_every_read_path(tmp_path: Path, monkeypatch) -> None:
    client, catalog, _links, headers = build(tmp_path, monkeypatch)
    work = approved_work(catalog)
    assert [item["assetId"] for item in client.get("/works/showcase", headers=headers["student"]).json()["works"]] == [work.asset_id]
    assert [item["assetId"] for item in client.get("/works/mine", headers=headers["student"]).json()["works"]] == [work.asset_id]
    assert [item["assetId"] for item in client.get("/works/review", headers=headers["teacher"]).json()["works"]] == [work.asset_id]

    deleted = client.delete(f"/works/{work.asset_id}", headers=headers["admin"])

    assert deleted.status_code == 200
    assert deleted.json()["status"] == "deleted"
    assert deleted.json()["deletedAt"] and deleted.json()["deletedBy"] == "admin-001"
    try:
        catalog.get(work.asset_id, "org-001")
    except KeyError:
        pass
    else:  # pragma: no cover - the trash must behave exactly like "not found"
        raise AssertionError("a trashed work must not resolve through catalog.get")
    assert catalog.get(work.asset_id, "org-001", include_deleted=True).deleted_at != ""
    assert catalog.list_for_owner("student-001", "org-001") == []
    assert catalog.list_for_review("org-001") == []
    assert catalog.list_showcase("org-001") == []
    assert client.get(f"/works/{work.asset_id}", headers=headers["admin"]).status_code == 404
    assert client.get(f"/works/{work.asset_id}", headers=headers["student"]).status_code == 404
    assert client.get("/works/showcase", headers=headers["student"]).json()["works"] == []


def test_trash_listing_reports_who_deleted_what_and_when(tmp_path: Path, monkeypatch) -> None:
    client, catalog, _links, headers = build(tmp_path, monkeypatch)
    work = approved_work(catalog)
    client.request("DELETE", f"/works/{work.asset_id}", headers=headers["admin"], json={"reason": "重复上传"})

    trash = client.get("/works/trash", headers=headers["admin"])

    assert trash.status_code == 200
    assert trash.json()["retentionDays"] == 30
    [row] = trash.json()["works"]
    assert row["assetId"] == work.asset_id
    assert row["title"] == work.title
    assert row["deletedAt"]
    assert row["deletedBy"] == "admin-001"
    assert row["deletedReason"] == "重复上传"


def test_restore_returns_the_work_to_its_original_listings(tmp_path: Path, monkeypatch) -> None:
    client, catalog, _links, headers = build(tmp_path, monkeypatch)
    work = approved_work(catalog)
    client.delete(f"/works/{work.asset_id}", headers=headers["admin"])

    restored = client.post(f"/works/{work.asset_id}/restore", headers=headers["admin"])

    assert restored.status_code == 200
    assert restored.json()["deletedAt"] == "" and restored.json()["deletedBy"] == "" and restored.json()["deletedReason"] == ""
    assert client.get(f"/works/{work.asset_id}", headers=headers["student"]).status_code == 200
    assert [item["assetId"] for item in client.get("/works/showcase", headers=headers["student"]).json()["works"]] == [work.asset_id]
    assert [item["assetId"] for item in client.get("/works/mine", headers=headers["student"]).json()["works"]] == [work.asset_id]
    assert client.get("/works/trash", headers=headers["admin"]).json()["works"] == []
    assert catalog.get(work.asset_id, "org-001").deleted_at == ""


def test_trashing_a_work_revokes_its_public_share_links(tmp_path: Path, monkeypatch) -> None:
    client, catalog, links, headers = build(tmp_path, monkeypatch)
    work = approved_work(catalog)
    token = client.post("/shares", headers=headers["student"], json={"assetId": work.asset_id}).json()["token"]
    assert client.get(f"/shares/public/{token}").status_code == 200

    deleted = client.delete(f"/works/{work.asset_id}", headers=headers["admin"])

    assert deleted.json()["revokedShares"] == 1
    assert links.is_accessible(token) is False
    assert client.get(f"/shares/public/{token}").status_code == 404
    assert client.get(f"/shares/public/{token}/media/cover").status_code == 404


def test_trashing_keeps_the_artifact_media_and_interactions_for_restore(tmp_path: Path, monkeypatch) -> None:
    client, catalog, _links, headers = build(tmp_path, monkeypatch)
    uploaded = client.post("/works/upload", headers=headers["teacher"], data={"title": "太阳系小网站", "publishAsExample": "true"}, files={"file": ("solar.html", b"<h1>solar</h1>", "text/html")}).json()
    asset_id = uploaded["assetId"]
    client.post(f"/works/{asset_id}/media/cover", headers=headers["admin"], files={"file": ("cover.png", b"\x89PNG\r\n\x1a\ncover", "image/png")})
    client.post(f"/works/{asset_id}/like", headers=headers["viewer"], json={"enabled": True})
    artifacts = WorkArtifactStore(os.environ["WORK_ARTIFACT_STORAGE_PATH"])
    showcase = ShowcaseMediaStore(os.environ["SHOWCASE_MEDIA_STORAGE_PATH"])
    interactions = WorkInteractionStore(os.environ["WORK_INTERACTION_STORAGE_PATH"])
    artifact_path = Path(os.environ["WORK_ARTIFACT_STORAGE_PATH"]) / artifacts.get(asset_id, "org-001").path

    client.delete(f"/works/{asset_id}", headers=headers["admin"])

    assert artifact_path.exists()
    assert artifacts.read(artifacts.get(asset_id, "org-001")) == b"<h1>solar</h1>"
    assert (Path(os.environ["SHOWCASE_MEDIA_STORAGE_PATH"]) / showcase.get(asset_id, "org-001", "cover").path).exists()
    assert interactions.like_count(asset_id) == 1

    client.post(f"/works/{asset_id}/restore", headers=headers["admin"])

    assert artifact_path.exists()
    assert client.get(f"/works/{asset_id}/download", headers=headers["teacher"]).content == b"<h1>solar</h1>"
    assert client.get(f"/works/{asset_id}/media/cover", headers=headers["admin"]).status_code == 200
    assert client.get(f"/works/{asset_id}/comments", headers=headers["viewer"]).json()["likeCount"] == 1


def test_purge_removes_every_related_record_permanently(tmp_path: Path, monkeypatch) -> None:
    client, catalog, links, headers = build(tmp_path, monkeypatch)
    uploaded = client.post("/works/upload", headers=headers["teacher"], data={"title": "全栈小站", "publishAsExample": "true"}, files={"file": ("site.zip", zip_package(), "application/zip")}).json()
    asset_id = uploaded["assetId"]
    assert uploaded["deployment"]["deploymentId"]
    client.post(f"/works/{asset_id}/media/cover", headers=headers["admin"], files={"file": ("cover.png", b"\x89PNG\r\n\x1a\ncover", "image/png")})
    client.post(f"/works/{asset_id}/like", headers=headers["viewer"], json={"enabled": True})
    client.post(f"/works/{asset_id}/favorite", headers=headers["viewer"], json={"enabled": True})
    token = client.post("/shares", headers=headers["teacher"], json={"assetId": asset_id}).json()["token"]
    artifact_path = Path(os.environ["WORK_ARTIFACT_STORAGE_PATH"]) / WorkArtifactStore(os.environ["WORK_ARTIFACT_STORAGE_PATH"]).get(asset_id, "org-001").path
    media_path = Path(os.environ["SHOWCASE_MEDIA_STORAGE_PATH"]) / ShowcaseMediaStore(os.environ["SHOWCASE_MEDIA_STORAGE_PATH"]).get(asset_id, "org-001", "cover").path

    purged = client.delete(f"/works/{asset_id}/purge", headers=headers["root"])

    # Fresh stores read the files back from disk, so they observe the purge.
    artifacts = WorkArtifactStore(os.environ["WORK_ARTIFACT_STORAGE_PATH"])
    deployments = DeploymentService(os.environ["DEPLOYMENT_STORAGE_PATH"])
    interactions = WorkInteractionStore(os.environ["WORK_INTERACTION_STORAGE_PATH"])
    showcase = ShowcaseMediaStore(os.environ["SHOWCASE_MEDIA_STORAGE_PATH"])

    assert purged.status_code == 200
    assert purged.json()["status"] == "purged"
    assert purged.json()["removed"]["artifacts"] == 1
    assert purged.json()["removed"]["showcaseMedia"] == 1
    assert purged.json()["removed"]["deployments"] == 1
    assert purged.json()["removed"]["shares"] == 1
    assert purged.json()["removed"]["interactions"] == 2
    assert not artifact_path.exists()
    assert not media_path.exists()
    for call in (
        lambda: artifacts.get(asset_id, "org-001"),
        lambda: showcase.get(asset_id, "org-001", "cover"),
        lambda: links.get(token),
        lambda: catalog.get(asset_id, "org-001", include_deleted=True),
    ):
        try:
            call()
        except KeyError:
            continue
        raise AssertionError("purge must leave no trace of the work")
    assert deployments.list_for_asset(asset_id, "org-001") == []
    assert interactions.like_count(asset_id) == 0 and interactions.favorite_count(asset_id) == 0
    assert client.get(f"/shares/public/{token}").status_code == 404
    assert client.get(f"/works/{asset_id}", headers=headers["admin"]).status_code == 404


def test_only_platform_admin_can_purge(tmp_path: Path, monkeypatch) -> None:
    client, catalog, _links, headers = build(tmp_path, monkeypatch)
    work = approved_work(catalog)
    client.delete(f"/works/{work.asset_id}", headers=headers["admin"])

    response = client.delete(f"/works/{work.asset_id}/purge", headers=headers["admin"])

    assert response.status_code == 403
    assert catalog.get(work.asset_id, "org-001", include_deleted=True).asset_id == work.asset_id


def test_trash_listing_is_isolated_per_organization(tmp_path: Path, monkeypatch) -> None:
    client, catalog, _links, headers = build(tmp_path, monkeypatch)
    mine = approved_work(catalog, title="我的作品")
    theirs = approved_work(catalog, owner="admin-002", organization="org-002", title="别的机构作品")
    client.delete(f"/works/{mine.asset_id}", headers=headers["admin"])
    client.delete(f"/works/{theirs.asset_id}", headers=headers["outsider"])

    my_trash = client.get("/works/trash", headers=headers["admin"])
    their_trash = client.get("/works/trash", headers=headers["outsider"])

    assert [row["assetId"] for row in my_trash.json()["works"]] == [mine.asset_id]
    assert [row["assetId"] for row in their_trash.json()["works"]] == [theirs.asset_id]
    assert client.post(f"/works/{theirs.asset_id}/restore", headers=headers["admin"]).status_code == 404


def test_students_cannot_read_the_trash_or_restore(tmp_path: Path, monkeypatch) -> None:
    client, catalog, _links, headers = build(tmp_path, monkeypatch)
    work = approved_work(catalog)
    client.delete(f"/works/{work.asset_id}", headers=headers["admin"])

    assert client.get("/works/trash", headers=headers["student"]).status_code == 403
    assert client.post(f"/works/{work.asset_id}/restore", headers=headers["student"]).status_code == 403


def test_legacy_rows_without_trash_columns_stay_readable(tmp_path: Path, monkeypatch) -> None:
    client, _catalog, _links, headers = build(tmp_path, monkeypatch)
    database_path = tmp_path / "legacy.sqlite3"
    CreativeAssetCatalog(database_path)  # creates the modern schema
    with sqlite3.connect(database_path) as connection:
        connection.execute("""insert into creative_assets (
            asset_id, project_id, organization_id, owner_user_id, kind, title, preview_url, prompt,
            review_state, featured
        ) values ('asset-legacy', 'p-legacy', 'org-001', 'student-001', 'text', '旧作品', '', '旧提示', 'approved', 0)""")
    legacy = CreativeAssetCatalog(database_path)

    asset = legacy.get("asset-legacy", "org-001")

    assert asset.deleted_at == "" and asset.deleted_by == "" and asset.deleted_reason == ""
    assert asset.is_deleted is False
    assert legacy.list_deleted("org-001") == []
    assert [item.asset_id for item in legacy.list_for_owner("student-001", "org-001")] == ["asset-legacy"]
    assert client.get("/works/trash", headers=headers["admin"]).json()["works"] == []


def test_trash_listing_pages_forward_so_older_deletions_are_reachable(tmp_path: Path, monkeypatch) -> None:
    """回收站原先把 200 件硬截断，更早删的谁都看不到。翻页必须真的往后走。"""
    client, catalog, _links, headers = build(tmp_path, monkeypatch)
    works = [approved_work(catalog, title=f"作品 {index}") for index in range(3)]
    for work in works:
        client.delete(f"/works/{work.asset_id}", headers=headers["admin"])

    first = client.get("/works/trash?limit=2&offset=0", headers=headers["admin"]).json()
    second = client.get("/works/trash?limit=2&offset=2", headers=headers["admin"]).json()
    beyond = client.get("/works/trash?limit=2&offset=9", headers=headers["admin"]).json()

    assert (first["offset"], first["limit"]) == (0, 2)
    assert len(first["works"]) == 2
    assert len(second["works"]) == 1
    page_ids = [row["assetId"] for row in first["works"]]
    next_ids = [row["assetId"] for row in second["works"]]
    # 两页不能重样，合起来正好是全部三件。
    assert not set(page_ids) & set(next_ids)
    assert set(page_ids) | set(next_ids) == {work.asset_id for work in works}
    assert beyond["works"] == []
