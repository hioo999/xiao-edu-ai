"""S5 集成回归：三态分离 + 版本审核 联合端到端验证。

验收：E1/E2/E5、I3/I7/I8、V6/V7、R05/R06/R15。

完整链路：学生生成网页 v1 → 提交 → 教师审核通过（锁定被审版本 v1）→ 学生继续生成 v2 →
断言：
① 草稿态不外泄（不进审核队列 / 不进展示墙 / 非作者学生 403 下载）——R05/R06/R15；
② 提交待审只进审核队列 1 条，仍不对外发布；
③ 审核通过后进展示墙、非作者学生可下载且内容为被审版本 v1；
④ 问题 B 根治：生成 v2 后审核队列仍只有 1 条该作品（不再堆副本）；
⑤ 已发布作品对外锁定被审版本 v1：即使生成 v2、丢失制品文件，下载仍重建 v1 而非 v2（I7/I8）。
"""
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.main import create_app
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.html_service import HtmlWorkspaceService
from packages.agent_runtime.src.dispatcher import AgentExecutionResult


class SequencedDispatcher:
    """每次调用返回不同文档，便于区分 v1 / v2。"""

    def __init__(self) -> None:
        self.calls = 0

    def dispatch(self, request, prompt: str, *, organization_id: str) -> AgentExecutionResult:
        self.calls += 1
        return AgentExecutionResult(agent_kind="html", html=f"<main>第{self.calls}版</main>", teaching_steps=["先确定主题"])


def _build_app(catalog: CreativeAssetCatalog, html_service: HtmlWorkspaceService) -> TestClient:
    auth = AuthService(users={
        "student": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
        "viewer": UserRecord("student-002", "org-001", "student", hash_password("password"), class_id="class-001"),
        "teacher": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
    })
    manager = AssistanceManager()
    manager.create("class-001", "org-001").teachers = {"teacher-001"}
    manager.open("class-001")
    return TestClient(create_app(auth_service=auth, creative_asset_catalog=catalog, html_service=html_service, assistance_manager=manager))


def _login(client: TestClient, name: str) -> dict[str, str]:
    token = client.post("/auth/login", json={"username": name, "password": "password"}).json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}


def test_full_tri_state_and_version_review_flow(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "artifacts"))
    catalog = CreativeAssetCatalog()
    client = _build_app(catalog, HtmlWorkspaceService(SequencedDispatcher()))
    student = _login(client, "student")
    teacher = _login(client, "teacher")
    viewer = _login(client, "viewer")

    # 1) 学生生成 v1
    gen1 = client.post("/projects/project-001/html/generate", headers=student, json={"prompt": "第一版"}).json()
    asset_id = gen1["assetId"]
    v1 = gen1["currentVersion"]["versionId"]
    assert gen1["currentVersion"]["html"] == "<main>第1版</main>"

    # 草稿态（R05/R06/R15）：不进审核队列、不进展示墙、非作者学生不能下载
    review_queue = client.get("/works/review", headers=teacher).json()["works"]
    assert all(work["assetId"] != asset_id for work in review_queue)
    showcase = client.get("/works/showcase", headers=viewer).json()["works"]
    assert all(work["assetId"] != asset_id for work in showcase)
    assert client.get(f"/works/{asset_id}/download", headers=viewer).status_code == 403

    # 2) 学生提交
    assert client.post(f"/works/{asset_id}/submit", headers=student).status_code == 200

    # 提交待审：进审核队列且仅 1 条，仍不对外发布
    review_queue = client.get("/works/review", headers=teacher).json()["works"]
    assert len([work for work in review_queue if work["assetId"] == asset_id]) == 1
    showcase = client.get("/works/showcase", headers=viewer).json()["works"]
    assert all(work["assetId"] != asset_id for work in showcase)

    # 3) 教师审核通过，锁定被审版本为 v1
    review = client.post(f"/works/{asset_id}/review", headers=teacher, json={"state": "approved", "featured": True, "reviewedVersionId": v1})
    assert review.status_code == 200
    assert review.json()["reviewState"] == "approved"
    assert review.json()["reviewedVersionId"] == v1

    # 已发布：进展示墙，非作者学生可下载且内容为被审版本 v1
    showcase = client.get("/works/showcase", headers=viewer).json()["works"]
    assert any(work["assetId"] == asset_id for work in showcase)
    dl = client.get(f"/works/{asset_id}/download", headers=viewer)
    assert dl.status_code == 200
    assert dl.text == "<main>第1版</main>"

    # 4) 学生继续生成 v2（同一作品，仅当前版本推进）
    gen2 = client.post("/projects/project-001/html/generate", headers=student, json={"prompt": "第二版"}).json()
    assert gen2["assetId"] == asset_id
    assert gen2["currentVersion"]["html"] == "<main>第2版</main>"

    # 问题 B 根治（I3）：生成 v2 后审核队列仍只有 1 条该作品
    review_queue = client.get("/works/review", headers=teacher).json()["works"]
    assert len([work for work in review_queue if work["assetId"] == asset_id]) == 1

    # 已发布且对外锁定被审版本 v1：即使生成 v2、丢失制品文件，下载仍重建 v1（I7/I8）
    WorkArtifactStore(tmp_path / "artifacts").delete(asset_id, "org-001")
    dl2 = client.get(f"/works/{asset_id}/download", headers=viewer)
    assert dl2.status_code == 200
    assert dl2.text == "<main>第1版</main>"
    assert dl2.text != "<main>第2版</main>"
