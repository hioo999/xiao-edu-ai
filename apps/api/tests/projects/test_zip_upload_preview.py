"""单个 zip / 单个 html 上传后必须「传上去就能看」。

背景：后台的「选择文件」控件一直写着 ``accept=".zip"``，但单文件 zip 原来只建
一条部署记录，``preview_url`` 是空的——传上去打不开、匿名展厅也看不到，等于白传。
单个 html 稍好（详情页用 srcDoc 预览），但同样进不了匿名展厅。

这里把三条路径的判据固化下来：纯静态包解包预览，要跑服务端的工程包仍走部署，
坏包不砸上传。
"""

from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PUBLIC_WORK_STORAGE_PATH", str(tmp_path / "public-works"))
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "work-artifacts"))
    monkeypatch.setenv("PLATFORM_DB_PATH", str(tmp_path / "platform.db"))
    monkeypatch.setenv("GENERATED_ASSET_STORAGE_PATH", str(tmp_path / "generated-assets"))
    monkeypatch.setenv("SHOWCASE_MEDIA_STORAGE_PATH", str(tmp_path / "showcase-media"))
    monkeypatch.setenv("WORK_INTERACTION_STORAGE_PATH", str(tmp_path / "work-interactions"))
    monkeypatch.setenv("DEPLOYMENT_STORAGE_PATH", str(tmp_path / "deployments"))
    monkeypatch.setenv("COURSE_STORAGE_PATH", str(tmp_path / "course-materials"))
    monkeypatch.setenv("LEARNING_STORAGE_PATH", str(tmp_path / "learning"))
    auth = AuthService(users={
        "teacher": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
        "student": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
    })
    return TestClient(create_app(auth_service=auth))


def _headers(client: TestClient) -> dict[str, str]:
    token = client.post("/auth/login", json={"username": "teacher", "password": "password"}).json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}


def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, blob in entries.items():
            archive.writestr(name, blob)
    return buffer.getvalue()


def _upload(client: TestClient, name: str, blob: bytes, content_type: str) -> dict:
    response = client.post(
        "/works/upload", headers=_headers(client),
        data={"publishAsExample": "true", "submitForReview": "true"},
        files={"file": (name, blob, content_type)},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_static_zip_unpacks_and_gets_a_preview_url(client: TestClient) -> None:
    """纯静态包：解包挂预览，不再只是躺在部署清单里。"""
    work = _upload(client, "site.zip", _zip({
        "index.html": b'<html><body><h1>ok</h1><link rel="stylesheet" href="css/a.css"></body></html>',
        "css/a.css": b"h1{color:#c33}",
    }), "application/zip")

    assert work["uploadMode"] == "folder"
    assert work["previewUrl"].startswith("/public-works/")
    assert work["previewUrl"].endswith("/index.html")
    assert work["deployment"] is None


def test_static_zip_relative_assets_are_served(client: TestClient) -> None:
    """解包后相对路径的样式表必须跟着能取到，否则页面还是白板。"""
    work = _upload(client, "site.zip", _zip({
        "index.html": b'<html><body><h1>ok</h1></body></html>',
        "css/a.css": b"h1{color:#c33}",
    }), "application/zip")

    base = work["previewUrl"].rsplit("/", 1)[0]
    assert client.get(work["previewUrl"]).content == b"<html><body><h1>ok</h1></body></html>"
    assert client.get(f"{base}/css/a.css").content == b"h1{color:#c33}"


def test_entry_page_need_not_be_called_index(client: TestClient) -> None:
    """入口叫 page.html 也要能开：相当多作品不是 index 命名。"""
    work = _upload(client, "site.zip", _zip({"page.html": b"<h1>p</h1>"}), "application/zip")

    assert work["uploadMode"] == "folder"
    assert work["previewUrl"].endswith("/page.html")


def test_server_side_project_stays_a_deployment_package(client: TestClient) -> None:
    """Node / Python 工程包不能拿去静态托管：跑不起来，还会把源码摊到公开目录。"""
    work = _upload(client, "app.zip", _zip({
        "index.html": b"<h1>build output</h1>",
        "package.json": b'{"dependencies":{"express":"4"}}',
        "server.py": b"print('x')",
    }), "application/zip")

    assert work["uploadMode"] == "deployment_package"
    assert work["previewUrl"] == ""
    assert work["deployment"] is not None


def test_zip_without_any_html_is_still_a_package(client: TestClient) -> None:
    work = _upload(client, "assets.zip", _zip({"a.css": b"h1{}"}), "application/zip")

    assert work["uploadMode"] == "deployment_package"
    assert work["previewUrl"] == ""


def test_broken_zip_does_not_fail_the_upload(client: TestClient) -> None:
    """坏包只降级，不报错——否则老师只会看到「上传失败」而不知道哪坏了。"""
    work = _upload(client, "broken.zip", b"not-a-zip", "application/zip")

    assert work["uploadMode"] == "deployment_package"
    assert work["previewUrl"] == ""
    assert work["deployment"] is None


def test_single_html_lands_in_public_works_so_gallery_can_show_it(client: TestClient) -> None:
    """单个 html 也要落进 public-works：匿名展厅只认 preview_url 或正文。"""
    work = _upload(client, "solo.html", b"<html><body><h1>solo</h1></body></html>", "text/html")

    # uploadMode 保持 static_html（前端提示语按它区分），只是多了预览地址。
    assert work["uploadMode"] == "static_html"
    assert work["previewUrl"].startswith("/public-works/")
    assert client.get(work["previewUrl"]).content == b"<html><body><h1>solo</h1></body></html>"

    gallery = client.get("/gallery/works").json()["works"]
    assert [item["assetId"] for item in gallery] == [work["assetId"]]


def test_all_three_upload_paths_are_visible_in_the_anonymous_gallery(client: TestClient) -> None:
    """三种上传都能在匿名展厅看到——「传上去了展厅里找不到」是最难解释的状态。"""
    headers = _headers(client)
    single = client.post("/works/upload", headers=headers,
                         data={"publishAsExample": "true", "submitForReview": "true"},
                         files={"file": ("a.html", b"<h1>a</h1>", "text/html")}).json()
    packaged = client.post("/works/upload", headers=headers,
                           data={"publishAsExample": "true", "submitForReview": "true"},
                           files={"file": ("b.zip", _zip({"index.html": b"<h1>b</h1>"}), "application/zip")}).json()
    folder = client.post("/works/upload-folder", headers=headers,
                         data={"paths": ["index.html"], "publishAsExample": "true", "submitForReview": "true"},
                         files=[("files", ("index.html", "<h1>c</h1>", "text/html"))]).json()

    visible = {item["assetId"] for item in client.get("/gallery/works").json()["works"]}
    assert {single["assetId"], packaged["assetId"], folder["assetId"]} <= visible
