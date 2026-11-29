from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.inspiration.catalog import InspirationCatalog
from apps.api.app.main import create_app


def _headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    token = client.post("/auth/admin/login", json={"username": username, "password": password}).json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}


def _app(tmp_path: Path) -> tuple[TestClient, InspirationCatalog]:
    users = {
        "admin-001": UserRecord("admin-001", "org-a", "platform_admin", hash_password("admin-pass")),
        "org-b": UserRecord("org-b", "org-b", "organization_admin", hash_password("orgb-pass")),
    }
    catalog = InspirationCatalog(tmp_path / "inspiration.db")
    client = TestClient(create_app(auth_service=AuthService(users), inspiration_catalog=catalog))
    return client, catalog


def _case_payload(**overrides: object) -> dict[str, object]:
    payload = {
        "title": "星空网页",
        "prompt": "用画布做一片会眨眼的星空",
        "capability": "html",
        "gradeMin": 3,
        "gradeMax": 6,
        "difficulty": "入门",
        "durationMinutes": 20,
        "interests": ["创意", "科学"],
        "organizationIds": ["org-a"],
    }
    payload.update(overrides)
    return payload


def test_admin_list_sees_created_case_and_other_org_admin_does_not(tmp_path: Path) -> None:
    client, _ = _app(tmp_path)
    admin = _headers(client, "admin-001", "admin-pass")
    other = _headers(client, "org-b", "orgb-pass")

    created = client.post("/inspiration", headers=admin, json=_case_payload())
    assert created.status_code == 200
    case_id = created.json()["caseId"]

    platform_view = client.get("/inspiration/manage", headers=admin)
    assert platform_view.status_code == 200
    assert any(item["caseId"] == case_id for item in platform_view.json()["cases"])

    # 机构管理员只看得到自己机构可见的卡：org-a 的卡对 org-b 不可见。
    other_view = client.get("/inspiration/manage", headers=other)
    assert other_view.status_code == 200
    assert all(item["caseId"] != case_id for item in other_view.json()["cases"])


def test_admin_can_update_case_content(tmp_path: Path) -> None:
    client, _ = _app(tmp_path)
    admin = _headers(client, "admin-001", "admin-pass")
    created = client.post("/inspiration", headers=admin, json=_case_payload()).json()

    updated = client.put(
        f"/inspiration/{created['caseId']}",
        headers=admin,
        json=_case_payload(title="星空网页（进阶版）", difficulty="进阶", durationMinutes=35, interests=["创意"]),
    )

    assert updated.status_code == 200
    body = updated.json()
    assert body["caseId"] == created["caseId"]
    assert body["title"] == "星空网页（进阶版）"
    assert body["difficulty"] == "进阶"
    assert body["durationMinutes"] == 35
    assert body["interests"] == ["创意"]


def test_update_keeps_attachment_and_scope(tmp_path: Path) -> None:
    client, catalog = _app(tmp_path)
    admin = _headers(client, "admin-001", "admin-pass")
    uploaded = client.post(
        "/inspiration/import",
        headers=admin,
        data={"title": "会动的太阳系", "prompt": "做一个太阳系轨道动画", "interests": "科学"},
        files={"file": ("solar.png", b"\x89PNG demo", "image/png")},
    ).json()

    updated = client.put(
        f"/inspiration/{uploaded['caseId']}",
        headers=admin,
        json={key: value for key, value in _case_payload(title="会动的太阳系（改）", prompt="加上行星名称").items() if key != "organizationIds"},
    ).json()

    # 附件不在编辑接口里换：改完标题不应把已上传的素材弄丢。
    assert updated["attachmentId"] == uploaded["attachmentId"]
    assert updated["attachmentFilename"] == "solar.png"
    # 归属仍按原卡片的机构范围（这张卡是 org-a 的导入，platform_admin 未显式改就保持）。
    assert catalog.get(uploaded["caseId"]).approved_organization_ids == {"org-a"}


def test_other_org_admin_cannot_edit_a_foreign_case(tmp_path: Path) -> None:
    client, _ = _app(tmp_path)
    admin = _headers(client, "admin-001", "admin-pass")
    other = _headers(client, "org-b", "orgb-pass")
    created = client.post("/inspiration", headers=admin, json=_case_payload()).json()

    response = client.put(f"/inspiration/{created['caseId']}", headers=other, json=_case_payload(title="越权改名"))

    assert response.status_code == 404
