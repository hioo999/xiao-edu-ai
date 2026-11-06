from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app
from apps.api.app.projects.html_service import HtmlWorkspaceService
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from packages.agent_runtime.src.dispatcher import AgentExecutionResult


class FakeDispatcher:
    def dispatch(self, request, prompt: str, *, organization_id: str) -> AgentExecutionResult:
        return AgentExecutionResult(
            agent_kind="html",
            html=f"<main>{prompt}</main>",
            teaching_steps=["先确定主题"],
        )


def test_authenticated_student_can_generate_html_version(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "artifacts"))
    auth = AuthService(
        users={
            "student-001": UserRecord(
                user_id="student-001",
                organization_id="org-001",
                role="student",
                password_hash=hash_password("student-password"),
            ),
            "student-002": UserRecord("student-002", "org-001", "student", hash_password("other-password")),
        }
    )
    client = TestClient(create_app(auth_service=auth, html_service=HtmlWorkspaceService(FakeDispatcher())))
    login = client.post("/auth/login", json={"username": "student-001", "password": "student-password"})
    headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}

    response = client.post(
        "/projects/project-001/html/generate",
        headers=headers,
        json={"prompt": "做一个海底世界网页"},
    )

    assert response.status_code == 200
    assert response.json()["assetId"].startswith("asset-")
    assert response.json()["currentVersion"]["versionId"].startswith("ver-")
    assert response.json()["currentVersion"]["html"] == "<main>做一个海底世界网页</main>"
    downloaded = client.get(f"/works/{response.json()['assetId']}/download", headers=headers)
    assert downloaded.status_code == 200
    assert downloaded.text == "<main>做一个海底世界网页</main>"
    other_login = client.post("/auth/login", json={"username": "student-002", "password": "other-password"})
    other_headers = {"Authorization": f"Bearer {other_login.json()['accessToken']}"}
    assert client.get(f"/works/{response.json()['assetId']}/download", headers=other_headers).status_code == 403
    WorkArtifactStore(tmp_path / "artifacts").delete(response.json()["assetId"], "org-001")
    legacy_download = client.get(f"/works/{response.json()['assetId']}/download", headers=headers)
    assert legacy_download.status_code == 200
    assert legacy_download.text == "<main>做一个海底世界网页</main>"
    client.post("/projects/project-001/html/generate", headers=headers, json={"prompt": "把网页改成星空主题"})
    # 问题 B 修复后，同一作品实体被复用（assetId 不变），下载反映最新版本内容。
    updated_snapshot = client.get(f"/works/{response.json()['assetId']}/download", headers=headers)
    assert updated_snapshot.text == "<main>把网页改成星空主题</main>"


def test_regenerating_a_webpage_reuses_the_same_asset(tmp_path, monkeypatch) -> None:
    """问题 B 根因回归：同一 project 多次生成不应在审核队列堆多个 asset 副本。"""
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "artifacts"))
    auth = AuthService(
        users={
            "student-001": UserRecord(
                user_id="student-001",
                organization_id="org-001",
                role="student",
                password_hash=hash_password("student-password"),
            ),
        }
    )
    client = TestClient(create_app(auth_service=auth, html_service=HtmlWorkspaceService(FakeDispatcher())))
    login = client.post("/auth/login", json={"username": "student-001", "password": "student-password"})
    headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}

    first = client.post("/projects/project-001/html/generate", headers=headers, json={"prompt": "第一版"})
    second = client.post("/projects/project-001/html/generate", headers=headers, json={"prompt": "第二版"})

    assert first.status_code == 200 and second.status_code == 200
    # 同一作品实体被复用：assetId 不变，仅版本推进。
    assert second.json()["assetId"] == first.json()["assetId"]
    assert second.json()["currentVersion"]["versionId"] != first.json()["currentVersion"]["versionId"]
    # 作品库 / 审核队列只应出现一条该 project 的作品。
    mine = client.get("/works/mine", headers=headers).json()["works"]
    matching = [work for work in mine if work["projectId"] == "project-001"]
    assert len(matching) == 1
    assert matching[0]["assetId"] == first.json()["assetId"]


def test_html_generation_requires_authenticated_student() -> None:
    response = TestClient(create_app()).post(
        "/projects/project-001/html/generate",
        json={"prompt": "做一个网页"},
    )

    assert response.status_code == 401


def test_student_can_list_restore_and_download_own_html_versions() -> None:
    auth = AuthService(users={"student-001": UserRecord("student-001", "org-001", "student", hash_password("student-password"))})
    client = TestClient(create_app(auth_service=auth, html_service=HtmlWorkspaceService(FakeDispatcher())))
    login = client.post("/auth/login", json={"username": "student-001", "password": "student-password"})
    headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}
    client.post("/projects/project-001/html/generate", headers=headers, json={"prompt": "第一版"})
    client.post("/projects/project-001/html/generate", headers=headers, json={"prompt": "第二版"})

    versions = client.get("/projects/project-001/html", headers=headers)
    version_ids = [item["versionId"] for item in versions.json()["versions"]]
    assert len(version_ids) == 2
    first_version_id = version_ids[0]
    restore = client.post(f"/projects/project-001/html/versions/{first_version_id}/restore", headers=headers)
    downloaded = client.get("/projects/project-001/html/download", headers=headers)

    assert restore.json()["currentVersionId"] == first_version_id
    assert downloaded.text == "<main>第一版</main>"
    reopened = client.get("/projects/project-001/html", headers=headers)
    assert reopened.json()["currentVersion"]["html"] == "<main>第一版</main>"
