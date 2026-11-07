"""大件作品正文按需返回（2026-11-07 展示墙修复）。

真实库 43 件可见作品的 ``content`` 合计 114 MB，单件最大 58 MB。内联进
``/works/showcase`` 的 JSON 会让学生端首次加载直接卡死。本组测试锁定：
列表与详情不内联大正文、改给 ``contentUrl``；按需端点与公开分享端点
带齐三态闸门，草稿/未审核内容不能借新端点外泄。
"""
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app
from apps.api.app.projects.asset_routes import CONTENT_INLINE_LIMIT, trash_payload
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.classrooms.assistance import AssistanceManager


def _fixture(big_content: str | None = None, *, approved: bool = True):
    auth = AuthService(users={
        "teacher": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
        "student": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
        "viewer": UserRecord("student-002", "org-001", "student", hash_password("password")),
    })
    catalog = CreativeAssetCatalog()
    asset = catalog.create(
        project_id="p-1", organization_id="org-001", owner_user_id="student-001",
        kind="webpage", title="大件网页", preview_url="", prompt="大件",
        content=big_content or "",
    )
    if approved:
        catalog._review(asset.asset_id, "org-001", "approved", True)
    manager = AssistanceManager()
    manager.create("class-001", "org-001").teachers = {"teacher-001"}
    manager.open("class-001")
    client = TestClient(create_app(auth_service=auth, creative_asset_catalog=catalog, assistance_manager=manager))
    def login(username: str) -> dict[str, str]:
        token = client.post("/auth/login", json={"username": username, "password": "password"}).json()["accessToken"]
        return {"Authorization": f"Bearer {token}"}
    return client, catalog, asset, login("teacher"), login("student"), login("viewer")


def test_large_content_is_not_inlined_and_is_served_on_demand() -> None:
    big = "<html>" + "x" * CONTENT_INLINE_LIMIT + "</html>"
    client, _, asset, teacher, student, viewer = _fixture(big)

    showcase = client.get("/works/showcase", headers=student).json()["works"]
    row = next(work for work in showcase if work["assetId"] == asset.asset_id)
    assert row["content"] == ""
    assert row["contentAvailable"] is True
    assert row["contentUrl"] == f"/works/{asset.asset_id}/content"

    detail = client.get(f"/works/{asset.asset_id}", headers=viewer).json()
    assert detail["content"] == ""
    assert detail["contentUrl"] == f"/works/{asset.asset_id}/content"

    fetched = client.get(f"/works/{asset.asset_id}/content", headers=viewer)
    assert fetched.status_code == 200
    assert fetched.text == big
    assert fetched.headers["content-type"].startswith("text/plain")

    # 列表端点一律不内联：我的作品 / 审核队列 / 回收站
    assert all(work["content"] == "" for work in client.get("/works/mine", headers=student).json()["works"])
    assert all(work["content"] == "" for work in client.get("/works/review", headers=teacher).json()["works"])
    assert trash_payload(asset)["content"] == ""


def test_small_content_stays_inline() -> None:
    small = "<html>hello</html>"
    client, _, asset, _, student, _ = _fixture(small)
    detail = client.get(f"/works/{asset.asset_id}", headers=student).json()
    assert detail["content"] == small
    assert detail["contentAvailable"] is True
    assert detail["contentUrl"] == ""
    assert client.get(f"/works/{asset.asset_id}/content", headers=student).text == small


def test_content_endpoint_blocks_drafts_and_missing_content() -> None:
    client, _, asset, _, _, viewer = _fixture(None, approved=False)
    assert client.get(f"/works/{asset.asset_id}/content", headers=viewer).status_code == 403
    # 作者本人可读草稿，但空正文仍应 404，不能拿 200 空串充数。
    student = {"Authorization": f"Bearer {client.post('/auth/login', json={'username': 'student', 'password': 'password'}).json()['accessToken']}"}
    assert client.get(f"/works/{asset.asset_id}/content", headers=student).status_code == 404


def test_public_share_exposes_large_content_only_through_its_own_endpoint() -> None:
    big = "<html>" + "y" * CONTENT_INLINE_LIMIT + "</html>"
    client, _, asset, _, student, _ = _fixture(big)
    created = client.post("/shares", headers=student, json={"assetId": asset.asset_id})
    assert created.status_code == 200
    token = created.json()["token"]

    share = client.get(f"/shares/public/{token}").json()["work"]
    assert share["content"] == ""
    assert share["contentAvailable"] is True
    assert share["contentUrl"] == f"/shares/public/{token}/content"
    assert client.get(f"/shares/public/{token}/content").text == big

    assert client.post(f"/shares/{token}/revoke", headers=student).status_code == 200
    assert client.get(f"/shares/public/{token}/content").status_code == 404
