"""账号资料（昵称 + 内置头像）。

边界三条：改资料不吊销会话（改个名字不该把人踢下线）、头像只认白名单、
写进库里的东西重启后还在（_users 是进程内缓存，只改内存等于没改）。
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api.app.auth.routes import create_auth_router
from apps.api.app.auth.service import AuthService, UserRecord, hash_password


def build_client(storage: Path | None = None) -> tuple[AuthService, TestClient]:
    service = AuthService(
        users={"student-001": UserRecord("student-001", "org-001", "student", hash_password("student-pass"))},
        storage_path=storage,
    )
    app = FastAPI()
    app.include_router(create_auth_router(service), prefix="/auth")
    return service, TestClient(app)


def login(client: TestClient) -> dict[str, str]:
    response = client.post("/auth/login", json={"username": "student-001", "password": "student-pass"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


def test_profile_update_keeps_session_and_reflects_in_me(tmp_path: Path) -> None:
    service, client = build_client(tmp_path / "identity.db")
    headers = login(client)

    response = client.patch("/auth/profile", headers=headers, json={"displayName": "  小  芽  ", "avatar": "sprout"})

    assert response.status_code == 200
    # 内部多余空白压成一个空格：前端拿到的就是最终值，不用再 trim 一次。
    assert response.json() == {"username": "student-001", "displayName": "小 芽", "avatar": "sprout"}
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["displayName"] == "小 芽"
    assert me.json()["avatar"] == "sprout"
    # 同一个 token 还能用 —— 改资料不该吊销会话
    assert service.user_for_id("student-001") is not None


def test_profile_update_rejects_avatar_outside_whitelist(tmp_path: Path) -> None:
    service, client = build_client(tmp_path / "identity.db")
    headers = login(client)

    response = client.patch("/auth/profile", headers=headers, json={"displayName": "小芽", "avatar": "avatar.png"})

    assert response.status_code == 422
    assert service.user_for_id("student-001").avatar == ""


def test_profile_survives_process_restart(tmp_path: Path) -> None:
    storage = tmp_path / "identity.db"
    _, client = build_client(storage)
    headers = login(client)
    client.patch("/auth/profile", headers=headers, json={"displayName": "海鸥老师", "avatar": "moon"})

    # 新进程：只剩库，没有内存缓存
    reloaded, resuming = build_client(storage)
    user = reloaded.user_for_id("student-001")

    assert user is not None
    assert (user.display_name, user.avatar) == ("海鸥老师", "moon")
    assert resuming.get("/auth/me", headers=login(resuming)).json()["displayName"] == "海鸥老师"


def test_empty_display_name_falls_back_without_error(tmp_path: Path) -> None:
    service, client = build_client(tmp_path / "identity.db")
    headers = login(client)
    client.patch("/auth/profile", headers=headers, json={"displayName": "小芽", "avatar": "star"})

    response = client.patch("/auth/profile", headers=headers, json={"displayName": "   ", "avatar": ""})

    assert response.status_code == 200
    assert response.json()["displayName"] == ""
    assert response.json()["avatar"] == ""
    assert client.get("/auth/me", headers=headers).json()["displayName"] == ""


def test_display_name_is_capped_at_twenty_four_characters(tmp_path: Path) -> None:
    _, client = build_client(tmp_path / "identity.db")
    headers = login(client)

    response = client.patch("/auth/profile", headers=headers, json={"displayName": "芽" * 40, "avatar": "leaf"})

    assert response.status_code == 200
    assert len(response.json()["displayName"]) == 24


def test_profile_update_requires_login(tmp_path: Path) -> None:
    _, client = build_client(tmp_path / "identity.db")

    response = client.patch("/auth/profile", json={"displayName": "小芽", "avatar": "star"})

    assert response.status_code == 401
