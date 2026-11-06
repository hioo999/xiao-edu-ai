"""S3 读取点改造守卫测试（设计 3.6 谓词 + R01/R04/R05/R06/R24/R29，验收 V6/V7/I1/I2/I6）。

核心不变量：草稿（work_state=draft）绝不对外可见——不进展示墙、不进审核队列、
不能生成分享链接、非作者会话取详情 403。但作者本人「我的作品」可正常管理草稿。
"""
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.main import create_app
from apps.api.app.projects.catalog import (
    CreativeAsset,
    CreativeAssetCatalog,
    is_in_review_queue,
    is_published,
)


def _asset(*, work_state: str, review_state: str, visibility: str = "organization", deleted_at: str = "") -> CreativeAsset:
    """直接构造带指定三态字段的 CreativeAsset，供谓词单元测试（不落库）。"""
    return CreativeAsset(
        "asset-x", "p-1", "org-001", "student-001", "image", "作品", "", "",
        review_state=review_state, visibility=visibility, work_state=work_state,
        deleted_at=deleted_at,
    )


def test_is_published_predicate() -> None:
    # 已提交 + 审核通过 + 机构可见 → 发布
    assert is_published(_asset(work_state="submitted", review_state="approved")) is True
    # 草稿（即使带着 approved 非法组合）不发布
    assert is_published(_asset(work_state="draft", review_state="approved")) is False
    # 已提交但未审
    assert is_published(_asset(work_state="submitted", review_state="pending")) is False
    # 已提交被驳回
    assert is_published(_asset(work_state="submitted", review_state="rejected")) is False
    # 已提交已通过但私有
    assert is_published(_asset(work_state="submitted", review_state="approved", visibility="private")) is False
    # 软删后不发布
    assert is_published(_asset(work_state="submitted", review_state="approved", deleted_at="2026-11-07T00:00:00+00:00")) is False


def test_is_in_review_queue_predicate() -> None:
    assert is_in_review_queue(_asset(work_state="submitted", review_state="pending")) is True
    assert is_in_review_queue(_asset(work_state="submitted", review_state="approved")) is False
    assert is_in_review_queue(_asset(work_state="draft", review_state="pending")) is False


def _build_app(catalog: CreativeAssetCatalog) -> TestClient:
    auth = AuthService(users={
        "student": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
        "viewer": UserRecord("student-002", "org-001", "student", hash_password("password"), class_id="class-001"),
        "teacher": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
    })
    manager = AssistanceManager()
    manager.create("class-001", "org-001").teachers = {"teacher-001"}
    manager.open("class-001")
    return TestClient(create_app(auth_service=auth, creative_asset_catalog=catalog, assistance_manager=manager))


def _login(client: TestClient, name: str) -> dict[str, str]:
    token = client.post("/auth/login", json={"username": name, "password": "password"}).json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}


def test_draft_does_not_leak_through_any_read_point() -> None:
    catalog = CreativeAssetCatalog()
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="我的草稿", preview_url="", prompt="草稿")
    # 未提交：work_state=draft, review_state=pending
    client = _build_app(catalog)
    student_headers = _login(client, "student")
    viewer_headers = _login(client, "viewer")
    teacher_headers = _login(client, "teacher")

    # I2：草稿不进展示墙
    showcase = client.get("/works/showcase", headers=viewer_headers).json()["works"]
    assert work.asset_id not in [w["assetId"] for w in showcase]

    # I1（反向）：草稿不进审核队列
    review = client.get("/works/review", headers=teacher_headers).json()["works"]
    assert work.asset_id not in [w["assetId"] for w in review]

    # I6：草稿不能生成公开分享链接 → 409
    share = client.post("/shares", headers=student_headers, json={"assetId": work.asset_id})
    assert share.status_code == 409

    # R01：非作者会话取草稿详情 → 403（不直接外泄）
    detail = client.get(f"/works/{work.asset_id}", headers=viewer_headers)
    assert detail.status_code == 403

    # R04：作者本人「我的作品」可正常看到草稿（不可在此拦创作态）
    mine = client.get("/works/mine", headers=student_headers).json()["works"]
    assert work.asset_id in [w["assetId"] for w in mine]

    # 提交后：进入审核队列
    submit = client.post(f"/works/{work.asset_id}/submit", headers=student_headers)
    assert submit.status_code == 200 and submit.json()["workState"] == "submitted"
    review_after = client.get("/works/review", headers=teacher_headers).json()["works"]
    assert work.asset_id in [w["assetId"] for w in review_after]


def test_illegal_draft_approved_combo_is_not_published() -> None:
    """R01/R06 兜底：即使有人绕过状态机直接把 review_state 写成 approved，
    只要 work_state 仍是 draft，就不对外可见。"""
    catalog = CreativeAssetCatalog()
    work = catalog.create(project_id="p-1", organization_id="org-001", owner_user_id="student-001", kind="image", title="越权", preview_url="", prompt="x")
    # 模拟非法组合：review_state=approved 但 work_state=draft
    from dataclasses import replace as _r
    illegal = _r(work, review_state="approved", work_state="draft")
    catalog._assets[work.asset_id] = illegal
    catalog._persist(illegal)

    client = _build_app(catalog)
    viewer_headers = _login(client, "viewer")

    showcase = client.get("/works/showcase", headers=viewer_headers).json()["works"]
    assert work.asset_id not in [w["assetId"] for w in showcase]
    detail = client.get(f"/works/{work.asset_id}", headers=viewer_headers)
    assert detail.status_code == 403
