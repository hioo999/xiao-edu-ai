from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api.app.auth.routes import create_auth_router
from apps.api.app.auth.service import AuthService, UserRecord, hash_password


def build_client() -> tuple[AuthService, TestClient]:
    service = AuthService(
        users={
            "admin-001": UserRecord(
                user_id="admin-001",
                organization_id="org-001",
                role="platform_admin",
                password_hash=hash_password("old-password"),
            )
        }
    )
    app = FastAPI()
    app.include_router(create_auth_router(service), prefix="/auth")
    return service, TestClient(app)


def admin_token(client: TestClient, password: str) -> str | None:
    response = client.post("/auth/admin/login", json={"username": "admin-001", "password": password})
    return response.json().get("accessToken") if response.status_code == 200 else None


def test_self_service_password_change_rotates_hash_and_revokes_sessions() -> None:
    _, client = build_client()
    token = admin_token(client, "old-password")
    assert token

    response = client.post(
        "/auth/password",
        json={"currentPassword": "old-password", "newPassword": "new-password"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "password_changed"}
    # 旧密码失效、新密码可用
    assert admin_token(client, "old-password") is None
    assert admin_token(client, "new-password")
    # 改密同时吊销了该账号全部会话，手里的旧 token 不能再访问
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_self_service_password_change_rejects_wrong_current_password() -> None:
    service, client = build_client()
    token = admin_token(client, "old-password")
    assert token

    response = client.post(
        "/auth/password",
        json={"currentPassword": "not-the-password", "newPassword": "new-password"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "当前密码不正确"
    # 失败不落库：原密码仍可登录
    assert admin_token(client, "old-password")
    assert service.login("admin-001", "old-password").user_id == "admin-001"


def test_self_service_password_change_rejects_reusing_the_same_password() -> None:
    _, client = build_client()
    token = admin_token(client, "old-password")
    assert token

    response = client.post(
        "/auth/password",
        json={"currentPassword": "old-password", "newPassword": "old-password"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "新密码不能与当前密码相同"


def test_self_service_password_change_requires_a_session_and_eight_characters() -> None:
    _, client = build_client()

    anonymous = client.post("/auth/password", json={"currentPassword": "old-password", "newPassword": "new-password"})
    assert anonymous.status_code == 401

    token = admin_token(client, "old-password")
    assert token
    too_short = client.post(
        "/auth/password",
        json={"currentPassword": "old-password", "newPassword": "short"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert too_short.status_code == 422
