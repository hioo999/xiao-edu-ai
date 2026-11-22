"""整个文件夹上传 + ``/public-works/`` 只读托管。

覆盖三件事：文件夹能传能开、不该放行的一律 404、危险包在入库前就被拒。
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app
from apps.api.app.projects import public_works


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
        "other-teacher": UserRecord("teacher-002", "org-002", "teacher", hash_password("password")),
        "admin": UserRecord("admin-001", "org-001", "organization_admin", hash_password("password")),
        "root": UserRecord("root-001", "org-001", "platform_admin", hash_password("password")),
    })
    return TestClient(create_app(auth_service=auth))


def _token(client: TestClient, username: str) -> str:
    # 管理员走 /auth/admin/login：/auth/login 会把管理员角色挡成 401。
    endpoint = "/auth/admin/login" if username in {"admin", "root"} else "/auth/login"
    return client.post(endpoint, json={"username": username, "password": "password"}).json()["accessToken"]


FOLDER = [
    ("我的作品", "我的作品/index.html", b'<!doctype html><html><head><link rel="stylesheet" href="css/site.css"></head><body><h1>folder</h1><img src="img/a.png"></body></html>'),
    ("我的作品", "我的作品/css/site.css", b"body{background:#faf8f4}"),
    ("我的作品", "我的作品/js/app.js", b"console.log('hi')"),
    ("我的作品", "我的作品/img/a.png", b"\x89PNG\r\n\x1a\n"),
]


def upload_folder(client: TestClient, token: str, entries=FOLDER, **data):
    files = [("files", (path.rsplit("/", 1)[-1], content, "application/octet-stream")) for _, path, content in entries]
    # ``data`` 必须是 dict：httpx 传 list[tuple] 时会被当成裸字节流，
    # multipart 根本不会生成（服务端只看到空 body，报「Field required」）。
    form: dict[str, object] = {"paths": [path for _, path, _ in entries]}
    form.update({key: str(value) for key, value in data.items()})
    return client.post("/works/upload-folder", headers={"Authorization": f"Bearer {token}"}, files=files, data=form)


def test_folder_upload_unpacks_and_serves_the_entry_page(client):
    token = _token(client, "teacher")
    response = upload_folder(client, token, title="验收文件夹", publishAsExample="true")

    assert response.status_code == 200, response.text
    work = response.json()
    assert work["uploadMode"] == "folder"
    assert work["kind"] == "webpage"
    assert work["origin"] == "teacher_upload"
    # 顶层目录名被剥掉，入口落在根目录，相对引用才对得上；
    # 载荷里的地址带一段签名（``/public-works/<id>/<sig>/index.html``），
    # 签名必须在路径里，子资源请求才继承得到。
    assert re.fullmatch(rf"/public-works/{work['assetId']}/[0-9a-f]{{24}}/index.html", work["previewUrl"]), work["previewUrl"]

    page = client.get(work["previewUrl"])
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert "sandbox" in page.headers["content-security-policy"]
    assert "folder" in page.text

    # 相对引用的资源也要能取到，否则作品打开是白屏 + 断图
    base = work["previewUrl"].rsplit("/", 1)[0]
    assert client.get(f"{base}/css/site.css").status_code == 200
    assert client.get(f"{base}/img/a.png").status_code == 200

    # HEAD 也要通（浏览器与 CDN 预检会用它）。HEAD 是按独立路由注册的：
    # 写进 GET 的 methods 列表会撞出重复 operationId，只写 GET 又不会自动补 HEAD。
    assert client.head(work["previewUrl"]).status_code == 200
    assert client.head(f"{base}/css/site.css").status_code == 200


def test_published_folder_is_also_reachable_without_the_signature(client):
    token = _token(client, "teacher")
    work = upload_folder(client, token, publishAsExample="true").json()
    clean = f"/public-works/{work['assetId']}/index.html"
    # 发布后是公开作品，干净地址（不带签名）照样能开，方便外部引用
    assert client.get(clean).status_code == 200
    assert client.get(f"/public-works/{work['assetId']}/css/site.css").status_code == 200


def test_unpublished_folder_is_not_public_but_staff_can_preview(client):
    token = _token(client, "teacher")
    work = upload_folder(client, token, submitForReview="false").json()
    assert work["workState"] == "draft"
    asset_id = work["assetId"]
    clean = f"/public-works/{asset_id}/index.html"

    # 草稿对外一律 404：这是「学生还在改」的那一档，不能靠猜网址看到
    assert client.get(clean).status_code == 404
    assert client.get(f"/public-works/{asset_id}/css/site.css").status_code == 404
    # 上传者带令牌可以看（接口层预览用；子资源要的是下面的路径签名）
    assert client.get(f"{clean}?t={token}").status_code == 200
    # 同机构管理员也可以看
    admin = _token(client, "admin")
    assert client.get(f"{clean}?t={admin}").status_code == 200
    # 别的机构教师不行
    outsider = _token(client, "other-teacher")
    assert client.get(f"{clean}?t={outsider}").status_code == 404


def test_unpublished_subresources_ride_the_signature_in_the_path(client):
    """回归：首页 200、css/js 404 的半张图。

    ``index.html?t=…`` 能开，但它引用 ``css/site.css`` 是相对地址 —— 浏览器解析时
    保留目录、丢掉查询串，于是子资源变成匿名请求被判 404。签名落在目录里才对得上，
    这条用例就是守这一层：签名段在，子资源 200；删掉签名段，子资源必须 404。
    """
    token = _token(client, "teacher")
    work = upload_folder(client, token, submitForReview="false").json()
    signed = work["previewUrl"]
    assert signed.endswith("/index.html")
    base = signed.rsplit("/", 1)[0]

    assert client.get(signed).status_code == 200
    assert client.get(f"{base}/css/site.css").status_code == 200
    assert client.get(f"{base}/js/app.js").status_code == 200
    assert client.get(f"{base}/img/a.png").status_code == 200
    # 签名段被改一个字符就不认，不能靠试出来
    flipped = "1" if base[-1] != "1" else "2"
    assert client.get(f"{base[:-1]}{flipped}/index.html").status_code == 404


def test_published_folder_is_public_after_approval(client):
    token = _token(client, "teacher")
    work = upload_folder(client, token, publishAsExample="true").json()
    assert work["reviewState"] == "approved"
    assert client.get(work["previewUrl"]).status_code == 200


@pytest.mark.parametrize("bad_path", ["../escape.html", "/etc/passwd", "C:/windows/x.html", "C:\\\\x.html"])
def test_folder_upload_rejects_path_traversal(client, bad_path):
    token = _token(client, "teacher")
    entries = [("root", "root/index.html", b"<h1>x</h1>"), ("root", bad_path, b"<h1>evil</h1>")]
    response = upload_folder(client, token, entries=entries)
    assert response.status_code == 422


def test_folder_upload_rejects_server_side_scripts(client):
    token = _token(client, "teacher")
    entries = [("root", "root/index.html", b"<h1>x</h1>"), ("root", "root/api.php", b"<?php echo 1;")]
    response = upload_folder(client, token, entries=entries)
    assert response.status_code == 422
    assert "不支持的文件类型" in response.json()["detail"]


def test_folder_without_entry_page_is_rejected(client):
    token = _token(client, "teacher")
    entries = [("root", "root/readme.txt", b"no entry")]
    response = upload_folder(client, token, entries=entries)
    assert response.status_code == 422
    assert "index.html" in response.json()["detail"]


def test_purging_a_work_removes_its_unpacked_folder(client):
    token = _token(client, "teacher")
    admin = _token(client, "root")
    work = upload_folder(client, token, publishAsExample="true").json()
    url = work["previewUrl"]
    assert client.get(url).status_code == 200

    # TestClient 的 delete() 不收 json=，带 body 的 DELETE 走 request()
    assert client.request("DELETE", f"/works/{work['assetId']}", headers={"Authorization": f"Bearer {admin}"}, json={"reason": "验收"}).status_code == 200
    assert client.delete(f"/works/{work['assetId']}/purge", headers={"Authorization": f"Bearer {admin}"}).status_code == 200
    # 文件必须一起清掉：只删库不删目录，下次同编号上传会读到旧文件
    assert client.get(url).status_code == 404


def test_static_route_refuses_files_outside_the_allowlist(client):
    token = _token(client, "teacher")
    work = upload_folder(client, token, publishAsExample="true").json()
    # 目录里不存在的文件、以及白名单外的后缀，都不能借路径猜出来
    assert client.get(f"/public-works/{work['assetId']}/secret.env").status_code == 404
    assert client.get(f"/public-works/{work['assetId']}/../platform.db").status_code == 404


def test_preview_url_signing_only_touches_folder_works(client):
    """签名只加在整包作品的地址上，外部 https 地址与空值原样返回。"""
    assert public_works.display_preview_url("asset-x", "https://example.com/a.html") == "https://example.com/a.html"
    assert public_works.display_preview_url("asset-x", "") == ""
    assert public_works.entry_from_preview_url("asset-x", "https://example.com/a.html") == ""

    signed = public_works.display_preview_url("asset-x", "/public-works/asset-x/sub/index.html")
    assert re.fullmatch(r"/public-works/asset-x/[0-9a-f]{24}/sub/index.html", signed), signed
    # 同一个作品两次出站签名必须一致，否则每次刷新都会换网址（缓存全废）
    assert signed == public_works.display_preview_url("asset-x", "/public-works/asset-x/sub/index.html")
    # 换一件作品签名必须不同，否则一个签名就能开所有包
    assert public_works.preview_signature("asset-x") != public_works.preview_signature("asset-y")


def test_head_route_does_not_pollute_openapi(client):
    """HEAD 必须能用，但不能在 OpenAPI 里多出一条同 operationId 的记录。

    ``methods=["GET", "HEAD"]`` 会生成两条 ``..._head`` 记录（FastAPI 打
    「Duplicate Operation ID」告警）；只写 GET 又不会自动补 HEAD。所以 HEAD 是
    用 ``add_api_route(..., include_in_schema=False)`` 单独挂的，这条用例把两件事
    一起钉住：GET/HEAD 都通、schema 里只有 get。
    """
    import warnings

    app = client.app
    app.openapi_schema = None
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        schema = app.openapi()

    duplicated = [str(item.message) for item in caught if "Duplicate Operation ID" in str(item.message)]
    assert duplicated == [], duplicated
    methods = {method.lower() for method in schema["paths"]["/public-works/{asset_id}/{relative_path}"]}
    assert methods == {"get"}, methods
