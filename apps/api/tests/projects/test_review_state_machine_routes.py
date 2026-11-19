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


def test_reject_reason_reaches_student_through_payload() -> None:
    """驳回理由必须出现在载荷里：学生端「我的作品」靠这句话知道要改什么。

    修复前 ``asset_payload`` 不带 ``review_note``，学生只看到「已退回」，
    管理端驳回时写的意见在库里躺着、没人看得见。
    """
    catalog = CreativeAssetCatalog()
    client = make_client(catalog)
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="t", preview_url="", prompt="x")
    student = _token(client, "student")
    teacher = _token(client, "teacher")
    client.post(f"/works/{work.asset_id}/submit", headers={"Authorization": f"Bearer {student}"})
    rejected = client.post(
        f"/works/{work.asset_id}/review",
        headers={"Authorization": f"Bearer {teacher}"},
        json={"state": "rejected", "reviewNote": "缺标题，补一句简介再来"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["reviewNote"] == "缺标题，补一句简介再来"

    # 学生侧列表同样能看到（列表走 include_content=False，别的字段可以不返回，这句必须有）
    listed = client.get("/works/mine", headers={"Authorization": f"Bearer {student}"})
    rows = {item["assetId"]: item for item in listed.json()["works"]}
    assert rows[work.asset_id]["reviewNote"] == "缺标题，补一句简介再来"

    # 重新送审后旧理由要清掉，否则学生改完还看到上一轮的批注
    resubmitted = client.post(f"/works/{work.asset_id}/resubmit", headers={"Authorization": f"Bearer {student}"})
    assert resubmitted.status_code == 200
    assert resubmitted.json()["reviewNote"] == ""


def test_batch_reject_writes_single_shared_reason() -> None:
    catalog = CreativeAssetCatalog()
    client = make_client(catalog)
    ids = [
        catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title=f"t{i}", preview_url="", prompt="x").asset_id
        for i in range(3)
    ]
    student = _token(client, "student")
    teacher = _token(client, "teacher")
    for asset_id in ids:
        client.post(f"/works/{asset_id}/submit", headers={"Authorization": f"Bearer {student}"})
    result = client.post(
        "/works/review/batch",
        headers={"Authorization": f"Bearer {teacher}"},
        json={"assetIds": ids, "state": "rejected", "featured": False, "reviewNote": "本批统一：封面与内容不符"},
    )
    assert result.status_code == 200
    payload = result.json()
    assert payload["reviewed"] == 3
    assert {item["reviewNote"] for item in payload["works"]} == {"本批统一：封面与内容不符"}


def test_published_work_can_be_taken_down_and_restored_via_routes() -> None:
    """管理端「下架」对已发布作品必须能用，且下架理由同样回传给学生。

    修复前 ``POST /works/{id}/review`` 的 rejected 一律走 M5，而 M5 要求 pending，
    已发布作品点「下架」永远 409 —— 展厅页那个按钮对任何真实作品都点不通。
    """
    catalog = CreativeAssetCatalog()
    client = make_client(catalog)
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="t", preview_url="", prompt="x")
    student = _token(client, "student")
    teacher = _token(client, "teacher")
    client.post(f"/works/{work.asset_id}/submit", headers={"Authorization": f"Bearer {student}"})
    assert client.post(f"/works/{work.asset_id}/review", headers={"Authorization": f"Bearer {teacher}"}, json={"state": "approved"}).status_code == 200

    taken = client.post(
        f"/works/{work.asset_id}/review",
        headers={"Authorization": f"Bearer {teacher}"},
        json={"state": "rejected", "reviewNote": "封面与内容不符"},
    )
    assert taken.status_code == 200
    assert taken.json()["reviewState"] == "rejected"
    assert taken.json()["reviewNote"] == "封面与内容不符"

    # 恢复走「重新送审」（M6→M2），再通过；不需要删了重传
    assert client.post(f"/works/{work.asset_id}/resubmit", headers={"Authorization": f"Bearer {student}"}).status_code == 200
    restored = client.post(f"/works/{work.asset_id}/review", headers={"Authorization": f"Bearer {teacher}"}, json={"state": "approved"})
    assert restored.status_code == 200
    assert restored.json()["reviewState"] == "approved"


def test_batch_takedown_handles_mixed_pending_and_approved() -> None:
    """批量下架会同时混着待审件与已发布件，两种起点都要走通。"""
    catalog = CreativeAssetCatalog()
    client = make_client(catalog)
    published = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="a", preview_url="", prompt="x")
    pending = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="b", preview_url="", prompt="x")
    student = _token(client, "student")
    teacher = _token(client, "teacher")
    for asset in (published, pending):
        client.post(f"/works/{asset.asset_id}/submit", headers={"Authorization": f"Bearer {student}"})
    client.post(f"/works/{published.asset_id}/review", headers={"Authorization": f"Bearer {teacher}"}, json={"state": "approved"})

    result = client.post(
        "/works/review/batch",
        headers={"Authorization": f"Bearer {teacher}"},
        json={"assetIds": [published.asset_id, pending.asset_id], "state": "rejected", "featured": False, "reviewNote": "统一撤下"},
    )
    assert result.status_code == 200
    assert result.json()["reviewed"] == 2
    assert {item["reviewState"] for item in result.json()["works"]} == {"rejected"}
