from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.app.auth.provision_batches import ProvisionBatchStore
from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app


def _client(tmp_path: Path) -> TestClient:
    users = {
        "admin-001": UserRecord("admin-001", "org-001", "organization_admin", hash_password("admin-pass")),
        "org-b": UserRecord("org-b", "org-b", "organization_admin", hash_password("orgb-pass")),
    }
    return TestClient(
        create_app(
            auth_service=AuthService(users),
            provision_batch_store=ProvisionBatchStore(tmp_path / "platform.db"),
        )
    )


def _headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    token = client.post("/auth/admin/login", json={"username": username, "password": password}).json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}


def _batch(client: TestClient, headers: dict[str, str], organization_id: str = "org-001", prefix: str = "stu") -> dict[str, object]:
    response = client.post(
        f"/organizations/{organization_id}/students/batch",
        headers=headers,
        json={"prefix": prefix, "count": 3, "classId": "class-001", "initialPassword": "student-pass", "initialCredits": 70},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_batch_provisioning_records_requested_and_created_counts(tmp_path: Path) -> None:
    client = _client(tmp_path)
    admin = _headers(client, "admin-001", "admin-pass")

    body = _batch(client, admin)
    batch = body["batch"]

    assert batch is not None
    assert batch["requested"] == 3
    assert batch["created"] == len(body["students"]) == 3
    assert batch["classId"] == "class-001"
    assert batch["initialCredits"] == 70
    assert sorted(batch["usernames"]) == sorted(student["username"] for student in body["students"])
    assert batch["batchId"].startswith("STU-")


def test_provision_batches_are_listed_newest_first_and_scoped_to_organization(tmp_path: Path) -> None:
    client = _client(tmp_path)
    admin = _headers(client, "admin-001", "admin-pass")
    first = _batch(client, admin, prefix="early")["batch"]
    second = _batch(client, admin, prefix="late")["batch"]

    listed = client.get("/organizations/org-001/provision-batches", headers=admin)
    assert listed.status_code == 200
    ids = [item["batchId"] for item in listed.json()["batches"]]
    assert ids[0] == second["batchId"]
    assert first["batchId"] in ids

    # 别的机构管理员既看不到这批记录，也不能越权查询本机构。
    other = _headers(client, "org-b", "orgb-pass")
    assert client.get("/organizations/org-001/provision-batches", headers=other).status_code == 403
    assert client.get("/organizations/org-b/provision-batches", headers=other).json()["batches"] == []


def test_same_prefix_continues_numbering_instead_of_reusing_names(tmp_path: Path) -> None:
    """同前缀重跑不会撞名：生成器自动续号，所以「跳过数」在正常路径恒为 0。"""
    client = _client(tmp_path)
    admin = _headers(client, "admin-001", "admin-pass")
    first = _batch(client, admin, prefix="dup")["batch"]
    second = _batch(client, admin, prefix="dup")["batch"]

    assert second["requested"] == 3
    assert second["created"] == 3
    assert set(first["usernames"]).isdisjoint(second["usernames"])


def test_batch_create_staff_continues_numbering_and_reports_created(tmp_path: Path) -> None:
    client = _client(tmp_path)
    admin = _headers(client, "admin-001", "admin-pass")

    first = client.post(
        "/organizations/org-001/staff/batch",
        headers=admin,
        json={"prefix": "teacher", "count": 3, "password": "teacher-pass", "role": "teacher"},
    )
    assert first.status_code == 200, first.text
    assert [item["username"] for item in first.json()["staff"]] == ["teacher-01", "teacher-02", "teacher-03"]
    assert all(item["initialPassword"] == "teacher-pass" for item in first.json()["staff"])

    # 同前缀再来一批：自动续号，不会撞名也不会覆盖已有老师。
    second = client.post(
        "/organizations/org-001/staff/batch",
        headers=admin,
        json={"prefix": "teacher", "count": 2, "password": "teacher-pass", "role": "teacher"},
    )
    assert [item["username"] for item in second.json()["staff"]] == ["teacher-04", "teacher-05"]
    assert second.json()["failed"] == []


def test_batch_create_staff_rejects_a_short_password(tmp_path: Path) -> None:
    client = _client(tmp_path)
    admin = _headers(client, "admin-001", "admin-pass")

    response = client.post(
        "/organizations/org-001/staff/batch",
        headers=admin,
        json={"prefix": "teacher", "count": 2, "password": "short", "role": "teacher"},
    )

    assert response.status_code == 422
