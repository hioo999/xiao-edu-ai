from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.html_service import HtmlWorkspaceService
from packages.agent_runtime.src.dispatcher import AgentExecutionResult


class SequencedDispatcher:
    """Returns a different document on every call so versions can be told apart."""

    def __init__(self) -> None:
        self.calls = 0

    def dispatch(self, request, prompt: str, *, organization_id: str) -> AgentExecutionResult:
        self.calls += 1
        return AgentExecutionResult(agent_kind="html", html=f"<main>第{self.calls}版</main>", teaching_steps=["先确定主题"])


def build_client(catalog: CreativeAssetCatalog):
    auth = AuthService(users={"student-001": UserRecord("student-001", "org-001", "student", hash_password("student-password"))})
    client = TestClient(create_app(auth_service=auth, creative_asset_catalog=catalog, html_service=HtmlWorkspaceService(SequencedDispatcher())))
    token = client.post("/auth/login", json={"username": "student-001", "password": "student-password"}).json()["accessToken"]
    return client, {"Authorization": f"Bearer {token}"}


def test_download_returns_the_reviewed_version_even_when_a_newer_version_shares_the_title(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "artifacts"))
    catalog = CreativeAssetCatalog()
    client, headers = build_client(catalog)

    first = client.post("/projects/project-001/html/generate", headers=headers, json={"prompt": "同一个标题的网页"}).json()
    second = client.post("/projects/project-001/html/generate", headers=headers, json={"prompt": "同一个标题的网页"}).json()

    # Both works carry the identical title (both titles come from prompt[:60]).
    first_work = client.get(f"/works/{first['assetId']}", headers=headers).json()
    second_work = client.get(f"/works/{second['assetId']}", headers=headers).json()
    assert first_work["title"] == second_work["title"]
    assert first_work["versionId"].startswith("ver-")
    assert second_work["versionId"].startswith("ver-")
    assert first_work["versionId"] != second_work["versionId"]

    # Losing the artifact must not silently upgrade the reviewed work to v2.
    WorkArtifactStore(tmp_path / "artifacts").delete(first["assetId"], "org-001")
    downloaded = client.get(f"/works/{first['assetId']}/download", headers=headers)

    assert downloaded.status_code == 200
    assert downloaded.text == first["currentVersion"]["html"]
    assert downloaded.text != second["currentVersion"]["html"]


def test_missing_version_is_reported_instead_of_serving_another_version(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "artifacts"))
    catalog = CreativeAssetCatalog()
    client, headers = build_client(catalog)
    generated = client.post("/projects/project-001/html/generate", headers=headers, json={"prompt": "同一个标题的网页"}).json()
    orphan = catalog.create(
        project_id="project-001", organization_id="org-001", owner_user_id="student-001",
        kind="webpage", title="同一个标题的网页", preview_url="", prompt="同一个标题的网页", version_id="project-001-v9",
    )

    missing = client.get(f"/works/{orphan.asset_id}/download", headers=headers)

    assert missing.status_code == 404
    assert missing.json()["detail"] == "作品文件缺失且版本已不存在"
    assert client.get(f"/works/{generated['assetId']}/download", headers=headers).status_code == 200


def test_legacy_work_without_version_id_still_falls_back_to_title_matching(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "artifacts"))
    catalog = CreativeAssetCatalog()
    client, headers = build_client(catalog)
    generated = client.post("/projects/project-001/html/generate", headers=headers, json={"prompt": "老数据网页"}).json()
    legacy = catalog.create(
        project_id="project-001", organization_id="org-001", owner_user_id="student-001",
        kind="webpage", title="老数据网页", preview_url="", prompt="老数据网页",
    )

    assert legacy.version_id == ""

    downloaded = client.get(f"/works/{legacy.asset_id}/download", headers=headers)

    assert downloaded.status_code == 200
    assert downloaded.text == generated["currentVersion"]["html"]
    # The fallback re-materialised the artifact out of the legacy title match.
    assert WorkArtifactStore(tmp_path / "artifacts").get(legacy.asset_id, "org-001").filename == "my-webpage.html"
