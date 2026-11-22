from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.classrooms.backfill import BACKFILL_REASON, backfill_memberships
from apps.api.app.main import create_app


def build_app(*, student_class_id: str | None = "class-001") -> tuple[TestClient, AuthService, AssistanceManager]:
    manager = AssistanceManager()
    classroom = manager.create("class-001", "org-001")
    classroom.teachers = {"teacher-001"}
    auth = AuthService(users={
        "admin-001": UserRecord("admin-001", "org-001", "organization_admin", hash_password("password")),
        "teacher-001": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
        "student-001": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id=student_class_id),
    })
    return TestClient(create_app(auth_service=auth, assistance_manager=manager)), auth, manager


def login(client: TestClient, username: str) -> dict[str, str]:
    # 管理员走 /auth/admin/login，学生与老师走 /auth/login，两个入口各自拒绝对方的角色。
    path = "/auth/admin/login" if username.startswith("admin") else "/auth/login"
    response = client.post(path, json={"username": username, "password": "password"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


def test_withdraw_ends_membership_and_clears_account_class() -> None:
    client, auth, manager = build_app()
    admin = login(client, "admin-001")
    enrolled = client.post("/classrooms/class-001/members", headers=admin, json={"studentId": "student-001", "reason": "分班"})
    assert enrolled.status_code == 200
    assert manager.active_class_for_student("student-001") == "class-001"

    response = client.post("/classrooms/class-001/members/student-001/withdraw", headers=admin, json={"reason": "转学"})

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["studentId"] == "student-001"
    assert payload["classId"] == "class-001"
    assert payload["previousClassId"] == "class-001"
    assert payload["membershipClosed"] is True
    assert payload["reason"] == "转学"
    assert payload["withdrawnAt"]
    # 两个真相源都清干净了：成员关系没有在读记录，账号上也不再挂班级。
    assert manager.active_class_for_student("student-001") is None
    assert auth.user_for_id("student-001").class_id is None
    history = manager.memberships_for_student("student-001")
    assert len(history) == 1 and history[0].left_at is not None and history[0].reason == "转学"


def test_withdrawn_student_can_no_longer_enter_the_classroom() -> None:
    client, _, _ = build_app()
    admin = login(client, "admin-001")
    client.post("/classrooms/class-001/members", headers=admin, json={"studentId": "student-001"})
    client.post("/classrooms/class-001/open", headers=admin)
    student = login(client, "student-001")
    assert client.post("/classrooms/class-001/presence", headers=student, json={}).status_code == 200

    client.post("/classrooms/class-001/members/student-001/withdraw", headers=admin, json={})

    denied = client.post("/classrooms/class-001/presence", headers=student, json={})
    assert denied.status_code == 403
    # 退班不是停用：账号照常能登、能拿到自己的会话信息，只是 classId 变成了空。
    me = client.get("/auth/me", headers=student)
    assert me.status_code == 200
    assert me.json()["classId"] is None


def test_withdraw_rejects_student_who_is_not_in_this_classroom() -> None:
    client, auth, manager = build_app(student_class_id="class-002")
    manager.create("class-002", "org-001").teachers = {"teacher-001"}
    admin = login(client, "admin-001")

    response = client.post("/classrooms/class-001/members/student-001/withdraw", headers=admin, json={})

    assert response.status_code == 409
    assert "class-002" in response.json()["detail"]
    # 409 不该动任何东西。
    assert auth.user_for_id("student-001").class_id == "class-002"


def test_withdraw_works_for_legacy_student_without_membership_record() -> None:
    """存量学生只有 platform_users.class_id、成员表里一条都没有 —— 退班照样要生效。"""
    client, auth, manager = build_app()
    admin = login(client, "admin-001")
    assert manager.memberships_for_student("student-001") == []

    response = client.post("/classrooms/class-001/members/student-001/withdraw", headers=admin, json={"reason": "存量退班"})

    assert response.status_code == 200, response.text
    assert response.json()["membershipClosed"] is False
    assert auth.user_for_id("student-001").class_id is None
    assert manager.active_class_for_student("student-001") is None


def test_withdraw_requires_administrator_role() -> None:
    client, auth, _ = build_app()
    teacher = login(client, "teacher-001")

    response = client.post("/classrooms/class-001/members/student-001/withdraw", headers=teacher, json={})

    assert response.status_code == 403
    assert auth.user_for_id("student-001").class_id == "class-001"


def test_withdraw_rolls_back_membership_when_account_update_fails() -> None:
    """清账号班级失败时，刚关掉的成员关系必须补回来 —— 不能留「关系断了、账号还指着旧班」的半截状态。"""
    client, auth, manager = build_app()
    admin = login(client, "admin-001")
    client.post("/classrooms/class-001/members", headers=admin, json={"studentId": "student-001"})

    def explode(*_args, **_kwargs):
        raise KeyError("student-001")

    auth.set_class = explode  # type: ignore[method-assign]
    response = client.post("/classrooms/class-001/members/student-001/withdraw", headers=admin, json={})

    assert response.status_code == 409
    assert "回滚" in response.json()["detail"]
    assert manager.active_class_for_student("student-001") == "class-001"
    assert len(manager.memberships_for_student("student-001")) == 1


def test_withdraw_drops_online_presence_and_assistance_grant() -> None:
    client, _, manager = build_app()
    admin = login(client, "admin-001")
    client.post("/classrooms/class-001/members", headers=admin, json={"studentId": "student-001"})
    client.post("/classrooms/class-001/open", headers=admin)
    student = login(client, "student-001")
    client.post("/classrooms/class-001/presence", headers=student, json={})
    client.post("/classrooms/class-001/assistance", headers=admin, json={"studentId": "student-001"})

    client.post("/classrooms/class-001/members/student-001/withdraw", headers=admin, json={})

    assert manager.students_for_classroom("class-001") == []
    assert not [key for key in manager.grants if key[2] == "student-001"]


def test_withdraw_survives_reload_from_disk(tmp_path) -> None:
    storage = tmp_path / "platform.db"
    manager = AssistanceManager(str(storage))
    manager.create("class-001", "org-001")
    manager.enroll_student("student-001", "org-001", "class-001", reason="分班")
    manager.withdraw_student("student-001", "class-001", reason="转学")

    reloaded = AssistanceManager(str(storage))

    assert reloaded.active_class_for_student("student-001") is None
    history = reloaded.memberships_for_student("student-001")
    assert len(history) == 1 and history[0].left_at is not None and history[0].reason == "转学"


def test_backfill_creates_memberships_for_legacy_students() -> None:
    manager = AssistanceManager()
    manager.create("class-001", "org-001")
    students = [
        UserRecord("student-001", "org-001", "student", "x", class_id="class-001"),
        UserRecord("student-002", "org-001", "student", "x", class_id=""),
        UserRecord("teacher-001", "org-001", "teacher", "x", class_id="class-001"),
    ]

    result = backfill_memberships(manager, students)

    assert result["created"] == 1
    assert manager.active_class_for_student("student-001") == "class-001"
    assert manager.memberships_for_student("student-001")[0].reason == BACKFILL_REASON
    assert manager.memberships_for_student("student-002") == []


def test_backfill_skips_unknown_classroom_and_existing_membership() -> None:
    manager = AssistanceManager()
    manager.create("class-001", "org-001")
    manager.enroll_student("student-001", "org-001", "class-001", reason="分班")
    students = [
        UserRecord("student-001", "org-001", "student", "x", class_id="class-001"),
        UserRecord("student-002", "org-001", "student", "x", class_id="class-404"),
    ]

    result = backfill_memberships(manager, students)

    assert result["created"] == 0
    assert result["skippedUnknownClass"] == ["student-002->class-404"]
    # 已有关系的学生不能被补出第二条历史。
    assert len(manager.memberships_for_student("student-001")) == 1


def test_backfill_reports_conflicting_class_without_overwriting() -> None:
    """成员关系说在 A 班、账号说在 B 班：以成员关系为准，只报冲突。"""
    manager = AssistanceManager()
    manager.create("class-001", "org-001")
    manager.create("class-002", "org-001")
    manager.enroll_student("student-001", "org-001", "class-001")

    result = backfill_memberships(manager, [UserRecord("student-001", "org-001", "student", "x", class_id="class-002")])

    assert result["created"] == 0
    assert result["conflicts"] == [{"studentId": "student-001", "membershipClassId": "class-001", "accountClassId": "class-002"}]
    assert manager.active_class_for_student("student-001") == "class-001"
