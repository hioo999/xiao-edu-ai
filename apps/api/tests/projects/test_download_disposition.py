from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.showcase_media import ShowcaseMediaStore


def build_client(tmp_path: Path) -> tuple[TestClient, dict[str, str], CreativeAssetCatalog]:
    catalog = CreativeAssetCatalog()
    auth = AuthService(users={"student-001": UserRecord("student-001", "org-001", "student", hash_password("student-password"))})
    client = TestClient(create_app(auth_service=auth, creative_asset_catalog=catalog))
    token = client.post("/auth/login", json={"username": "student-001", "password": "student-password"}).json()["accessToken"]
    return client, {"Authorization": f"Bearer {token}"}, catalog


def create_work(catalog: CreativeAssetCatalog, kind: str = "text"):
    return catalog.create(project_id="project-001", organization_id="org-001", owner_user_id="student-001", kind=kind, title="我的报告", preview_url="", prompt="写一份报告")


def test_downloading_a_work_with_a_chinese_filename_does_not_fail(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "artifacts"))
    client, headers, catalog = build_client(tmp_path)
    asset = create_work(catalog)
    content = b"hello-report"
    WorkArtifactStore(tmp_path / "artifacts").save(asset.asset_id, "org-001", "我的创作 报告.txt", "text/plain", content)

    response = client.get(f"/works/{asset.asset_id}/download", headers=headers)

    assert response.status_code == 200
    assert response.content == content
    disposition = response.headers["content-disposition"]
    assert "filename*=UTF-8''" in disposition
    assert "%E6%88%91%E7%9A%84" in disposition
    fallback = disposition.split('filename="', 1)[1].split('"', 1)[0]
    assert fallback and fallback.isascii()


def test_downloading_a_work_whose_file_is_gone_is_a_404_not_a_500(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "artifacts"))
    client, headers, catalog = build_client(tmp_path)
    asset = create_work(catalog)
    store = WorkArtifactStore(tmp_path / "artifacts")
    artifact = store.save(asset.asset_id, "org-001", "报告.txt", "text/plain", b"content")
    (tmp_path / "artifacts" / artifact.path).unlink()

    response = client.get(f"/works/{asset.asset_id}/download", headers=headers)

    assert response.status_code == 404
    assert response.json()["detail"] == "作品文件缺失，无法下载"


def test_downloading_an_unknown_work_still_reports_work_not_found(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "artifacts"))
    client, headers, _catalog = build_client(tmp_path)

    response = client.get("/works/asset-does-not-exist/download", headers=headers)

    assert response.status_code == 404
    assert response.json()["detail"] == "work not found"


def test_showcase_media_with_a_chinese_filename_uses_an_inline_rfc5987_header(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SHOWCASE_MEDIA_STORAGE_PATH", str(tmp_path / "showcase-media"))
    client, headers, catalog = build_client(tmp_path)
    asset = create_work(catalog, kind="image")
    ShowcaseMediaStore(tmp_path / "showcase-media").save(asset.asset_id, "org-001", "cover", "封面 图片.png", "image/png", b"image-bytes")

    response = client.get(f"/works/{asset.asset_id}/media/cover", headers=headers)

    assert response.status_code == 200
    assert response.content == b"image-bytes"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("inline")
    assert "filename*=UTF-8''" in disposition


def test_showcase_media_whose_file_is_gone_is_a_404_not_a_500(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SHOWCASE_MEDIA_STORAGE_PATH", str(tmp_path / "showcase-media"))
    client, headers, catalog = build_client(tmp_path)
    asset = create_work(catalog, kind="image")
    store = ShowcaseMediaStore(tmp_path / "showcase-media")
    media = store.save(asset.asset_id, "org-001", "cover", "封面.png", "image/png", b"image-bytes")
    (tmp_path / "showcase-media" / media.path).unlink()

    response = client.get(f"/works/{asset.asset_id}/media/cover", headers=headers)

    assert response.status_code == 404
    assert response.json()["detail"] == "展示媒体文件缺失"
