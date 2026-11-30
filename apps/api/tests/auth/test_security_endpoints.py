from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app


def test_authenticated_user_can_read_current_session_identity() -> None:
    service = AuthService(users={"student": UserRecord("student-001", "org-001", "student", hash_password("password"))})
    client = TestClient(create_app(service))
    login = client.post("/auth/login", json={"username": "student", "password": "password"})

    response = client.get("/auth/me", headers={"Authorization": f"Bearer {login.json()['accessToken']}"})

    # username 是给「账号设置」页显示「你是哪个账号」用的，多人共用设备时确认身份靠它。
    # displayName / avatar 是本人可改的展示资料，没设过时返回空串。
    assert response.json() == {"userId": "student-001", "username": "student", "organizationId": "org-001", "role": "student", "classId": None, "displayName": "", "avatar": ""}
