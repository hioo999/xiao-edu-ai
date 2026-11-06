"""S1 写入口统一守卫测试（U2）：证明 W07/W08/W09 与 submit/withdraw 都经 AssetStateMachine，
消除绕过迁移合法性的直写路径（设计 3.4 / 3.5）。

全部用 TestClient 走真实 HTTP 端点，不直连 catalog.review。
"""

from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.classrooms.assistance import AssistanceManager


def classroom_manager() -> AssistanceManager:
    manager = AssistanceManager()
    manager.create("class-001", "org-001").teachers = {"teacher-001"}
    manager.open("class-001")
    return manager


def make_client(catalog: CreativeAssetCatalog) -> TestClient:
    auth = AuthService(users={
        "teacher": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
        "student": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
        "other": UserRecord("student-002", "org-001", "student", hash_password("password")),
    })
    return TestClient(create_app(auth_service=auth, creative_asset_catalog=catalog, assistance_manager=classroom_manager()))


def _token(client: TestClient, username: str) -> str:
    return client.post("/auth/login", json={"username": username, "password": "password"}).json()["accessToken"]


def test_single_review_rejects_pending_state_with_422() -> None:
    catalog = CreativeAssetCatalog()
    client = make_client(catalog)
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="t", preview_url="", prompt="x")
    teacher = _token(client, "teacher")
    # 单条审核枚举不再允许 pending（设计 N2 / I4）：schema 层直接 422
    resp = client.post(f"/works/{work.asset_id}/review", headers={"Authorization": f"Bearer {teacher}"}, json={"state": "pending", "featured": False})
    assert resp.status_code == 422


def test_route_blocks_direct_reapprove_of_approved_work() -> None:
    catalog = CreativeAssetCatalog()
    client = make_client(catalog)
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="t", preview_url="", prompt="x")
    student = _token(client, "student")
    teacher = _token(client, "teacher")
    assert client.post(f"/works/{work.asset_id}/submit", headers={"Authorization": f"Bearer {student}"}).status_code == 200
    assert client.post(f"/works/{work.asset_id}/review", headers={"Authorization": f"Bearer {teacher}"}, json={"state": "approved", "featured": True}).status_code == 200
    # 已通过作品再次「通过」须经重新提交，直接审返回 409（非 pending，N3/N2 变体）
    again = client.post(f"/works/{work.asset_id}/review", headers={"Authorization": f"Bearer {teacher}"}, json={"state": "approved", "featured": True})
    assert again.status_code == 409


def test_rejected_work_cannot_be_approved_directly_via_route() -> None:
    catalog = CreativeAssetCatalog()
    client = make_client(catalog)
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="t", preview_url="", prompt="x")
    student = _token(client, "student")
    teacher = _token(client, "teacher")
    client.post(f"/works/{work.asset_id}/submit", headers={"Authorization": f"Bearer {student}"})
    client.post(f"/works/{work.asset_id}/review", headers={"Authorization": f"Bearer {teacher}"}, json={"state": "rejected", "reviewNote": "缺标题"})
    # 被驳回直接通过 → 409（N3：必须 resubmit→submit 重新入队）
    approved = client.post(f"/works/{work.asset_id}/review", headers={"Authorization": f"Bearer {teacher}"}, json={"state": "approved"})
    assert approved.status_code == 409


def test_student_cannot_submit_others_work() -> None:
    catalog = CreativeAssetCatalog()
    client = make_client(catalog)
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="t", preview_url="", prompt="x")
    other = _token(client, "other")
    resp = client.post(f"/works/{work.asset_id}/submit", headers={"Authorization": f"Bearer {other}"})
    assert resp.status_code in (403, 404)


def test_withdraw_returns_submitted_work_to_draft() -> None:
    catalog = CreativeAssetCatalog()
    client = make_client(catalog)
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="t", preview_url="", prompt="x")
    student = _token(client, "student")
    assert client.post(f"/works/{work.asset_id}/submit", headers={"Authorization": f"Bearer {student}"}).status_code == 200
    withdrawn = client.post(f"/works/{work.asset_id}/withdraw", headers={"Authorization": f"Bearer {student}"})
    assert withdrawn.status_code == 200
    assert withdrawn.json()["workState"] == "draft"


def test_draft_cannot_be_approved_without_submit() -> None:
    catalog = CreativeAssetCatalog()
    client = make_client(catalog)
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="t", preview_url="", prompt="x")
    teacher = _token(client, "teacher")
    # 草稿未提交，教师直接审 → 409（N1：没交的东西不能审）
    resp = client.post(f"/works/{work.asset_id}/review", headers={"Authorization": f"Bearer {teacher}"}, json={"state": "approved"})
    assert resp.status_code == 409
