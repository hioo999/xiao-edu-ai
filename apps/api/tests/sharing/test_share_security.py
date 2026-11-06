from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from apps.api.app.audit.service import AuditLog
from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.main import create_app
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.sharing.links import ShareLinkService


def classroom_manager() -> AssistanceManager:
    manager = AssistanceManager()
    manager.create("class-001", "org-001").teachers = {"teacher-001"}
    manager.open("class-001")
    return manager


def build_app(catalog: CreativeAssetCatalog | None = None, links: ShareLinkService | None = None, audit: AuditLog | None = None):
    auth = AuthService(users={
        "teacher": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
        "student": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
        "classmate": UserRecord("student-002", "org-001", "student", hash_password("password"), class_id="class-001"),
        "admin": UserRecord("admin-001", "org-001", "organization_admin", hash_password("password")),
    })
    application = create_app(
        auth_service=auth,
        creative_asset_catalog=catalog or CreativeAssetCatalog(),
        share_link_service=links,
        audit_log=audit,
        assistance_manager=classroom_manager(),
    )
    return TestClient(application)


def login(client: TestClient, name: str, *, staff: bool = False) -> dict[str, str]:
    path = "/auth/admin/login" if staff else "/auth/login"
    token = client.post(path, json={"username": name, "password": "password"}).json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}


def approved_work(catalog: CreativeAssetCatalog, *, visibility: str = "organization", title: str = "星空网页"):
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title=title, preview_url="", prompt=title)
    if visibility != "organization":
        catalog.update_metadata(work.asset_id, "org-001", visibility=visibility)
    return catalog._review(work.asset_id, "org-001", "approved", False)


def test_private_approved_work_cannot_be_shared_publicly() -> None:
    catalog = CreativeAssetCatalog()
    work = approved_work(catalog, visibility="private")
    client = build_app(catalog)
    headers = login(client, "student")

    response = client.post("/shares", headers=headers, json={"assetId": work.asset_id})

    assert response.status_code == 422
    assert response.json()["detail"] == "作品未设为机构可见，不能生成公开分享链接"


def test_organization_visible_approved_work_can_be_shared() -> None:
    catalog = CreativeAssetCatalog()
    work = approved_work(catalog)
    client = build_app(catalog)
    headers = login(client, "student")

    response = client.post("/shares", headers=headers, json={"assetId": work.asset_id})

    assert response.status_code == 200
    payload = response.json()
    assert payload["token"]
    assert payload["shareUrl"] == f"/share/{payload['token']}"
    assert client.get(f"/shares/public/{payload['token']}").status_code == 200


def test_existing_share_stops_working_after_the_work_is_made_private() -> None:
    catalog = CreativeAssetCatalog()
    work = approved_work(catalog)
    client = build_app(catalog)
    student_headers = login(client, "student")
    admin_headers = login(client, "admin", staff=True)
    token = client.post("/shares", headers=student_headers, json={"assetId": work.asset_id}).json()["token"]
    assert client.get(f"/shares/public/{token}").status_code == 200

    hidden = client.put(f"/works/{work.asset_id}/metadata", headers=admin_headers, json={"visibility": "private"})

    assert hidden.status_code == 200
    assert client.get(f"/shares/public/{token}").status_code == 404


def test_share_list_only_exposes_live_links_and_revoked_ones_disappear() -> None:
    catalog = CreativeAssetCatalog()
    links = ShareLinkService()
    work = approved_work(catalog)
    client = build_app(catalog, links)
    headers = login(client, "student")
    created = client.post("/shares", headers=headers, json={"assetId": work.asset_id}).json()["token"]
    expired = links.create(work.asset_id, expires_at=datetime.now(timezone.utc) - timedelta(hours=1), allow_download=False, organization_id="org-001", owner_user_id="student-001")
    revoked = links.create(work.asset_id, expires_at=datetime.now(timezone.utc) + timedelta(hours=1), allow_download=False, organization_id="org-001", owner_user_id="student-001")
    links.revoke(revoked.token)

    listed = client.get(f"/works/{work.asset_id}/shares", headers=headers)

    assert listed.status_code == 200
    tokens = [item["token"] for item in listed.json()["shares"]]
    assert tokens == [created]
    assert expired.token not in tokens
    assert listed.json()["shares"][0]["shareUrl"] == f"/share/{created}"
    assert listed.json()["shares"][0]["revoked"] is False
    assert listed.json()["shares"][0]["expiresAt"]

    revoked_response = client.post(f"/shares/{created}/revoke", headers=headers)

    assert revoked_response.status_code == 200
    assert client.get(f"/works/{work.asset_id}/shares", headers=headers).json()["shares"] == []


def test_revoked_link_is_unavailable_immediately() -> None:
    catalog = CreativeAssetCatalog()
    work = approved_work(catalog)
    client = build_app(catalog)
    headers = login(client, "student")
    token = client.post("/shares", headers=headers, json={"assetId": work.asset_id}).json()["token"]

    assert client.post(f"/shares/{token}/revoke", headers=headers).status_code == 200

    assert client.get(f"/shares/public/{token}").status_code == 404
    assert client.get(f"/works/{work.asset_id}/shares", headers=headers).json()["shares"] == []


def test_students_cannot_list_someone_elses_share_links() -> None:
    catalog = CreativeAssetCatalog()
    work = approved_work(catalog)
    client = build_app(catalog)
    owner_headers = login(client, "student")
    classmate_headers = login(client, "classmate")
    client.post("/shares", headers=owner_headers, json={"assetId": work.asset_id})

    response = client.get(f"/works/{work.asset_id}/shares", headers=classmate_headers)

    assert response.status_code == 403


def test_teacher_and_admin_can_list_links_of_a_managed_student_work() -> None:
    catalog = CreativeAssetCatalog()
    work = approved_work(catalog)
    client = build_app(catalog)
    owner_headers = login(client, "student")
    token = client.post("/shares", headers=owner_headers, json={"assetId": work.asset_id}).json()["token"]

    for headers in (login(client, "teacher"), login(client, "admin", staff=True)):
        listed = client.get(f"/works/{work.asset_id}/shares", headers=headers)
        assert listed.status_code == 200
        assert [item["token"] for item in listed.json()["shares"]] == [token]


def test_share_creation_and_revocation_are_audited() -> None:
    catalog = CreativeAssetCatalog()
    audit = AuditLog()
    work = approved_work(catalog)
    client = build_app(catalog, audit=audit)
    headers = login(client, "student")
    token = client.post("/shares", headers=headers, json={"assetId": work.asset_id}).json()["token"]
    client.post(f"/shares/{token}/revoke", headers=headers)

    created = audit.list_for_organization("org-001", action="work.share_created")
    revoked = audit.list_for_organization("org-001", action="work.share_revoked")

    assert [(record.actor_id, record.target_type, record.target_id) for record in created] == [("student-001", "share_link", token)]
    assert [(record.actor_id, record.target_type, record.target_id) for record in revoked] == [("student-001", "share_link", token)]
