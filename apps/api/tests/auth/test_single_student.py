"""单个插班生开户：用户名由管理员指定，账号、成员关系、账本三处一起写。"""

from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.main import create_app
from apps.api.app.usage.service import UsageLedger


def single_student_client(tmp_path):
    auth = AuthService({
        "org-admin": UserRecord("org-admin-id", "org-1", "organization_admin", hash_password("admin-password")),
    })
    classrooms = AssistanceManager()
    classrooms.create("class-1", "org-1")
    ledger = UsageLedger({}, tmp_path / "usage-single-student.db")
    client = TestClient(create_app(auth, usage_ledger=ledger, assistance_manager=classrooms))
    token = client.post("/auth/admin/login", json={"username": "org-admin", "password": "admin-password"}).json()["accessToken"]
    return client, auth, classrooms, ledger, {"Authorization": f"Bearer {token}"}


def test_single_student_account_has_membership_and_ledger(tmp_path) -> None:
    client, auth, classrooms, ledger, headers = single_student_client(tmp_path)

    created = client.post("/organizations/org-1/students", headers=headers, json={
        "username": "transfer-001",
        "password": "student-password",
        "classId": "class-1",
        "initialCredits": 60,
    })
    assert created.status_code == 200, created.text
    assert created.json()["username"] == "transfer-001"
    assert created.json()["userId"] == "transfer-001"

    # 新账号立刻能登录，不用再改一次密码。
    assert client.post("/auth/login", json={"username": "transfer-001", "password": "student-password"}).status_code == 200

    # 班级两个真相源都写了，不留悬挂 class_id。
    assert auth.user_for_id("transfer-001").class_id == "class-1"
    memberships = [item for item in classrooms.memberships if item.student_id == "transfer-001" and item.left_at is None]
    assert len(memberships) == 1
    assert memberships[0].class_id == "class-1"

    # 额度与发放流水各一条，和批量开户口径一致。
    credits = [item for item in ledger.summary("student", "transfer-001") if item["metric"] == "credits"]
    assert credits[0]["limit"] == 60
    grants = [entry for entry in ledger.list_entries(scope="student", scope_id="transfer-001", metric="credits", limit=50) if entry.kind == "grant"]
    assert len(grants) == 1
    assert grants[0].amount == 60


def test_single_student_rejects_duplicate_and_short_password(tmp_path) -> None:
    client, _, _, _, headers = single_student_client(tmp_path)
    payload = {"username": "transfer-002", "password": "student-password", "classId": "class-1"}
    assert client.post("/organizations/org-1/students", headers=headers, json=payload).status_code == 200

    duplicate = client.post("/organizations/org-1/students", headers=headers, json=payload)
    assert duplicate.status_code == 422
    short = client.post("/organizations/org-1/students", headers=headers, json={"username": "transfer-003", "password": "123", "classId": "class-1"})
    assert short.status_code == 422
