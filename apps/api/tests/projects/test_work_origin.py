"""Work provenance (``origin``) separates student work from teacher uploads.

The contract under test:

* every write path stamps an explicit ``origin`` — no work may end up with an
  empty/unknown provenance, otherwise the showcase cannot label it at all;
* ``teacher_upload`` works carry the original file name in ``origin_ref`` so a
  batch can be traced back;
* two teacher uploads never share a ``project_id`` any more;
* ``/works/showcase`` and ``/works/review`` can filter by ``origin`` while the
  unfiltered behaviour stays exactly as before;
* rows written before the column existed are back-filled once from the
  ``upload-`` ``project_id`` prefix, and the back-fill is idempotent.
"""

import sqlite3
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.main import create_app
from apps.api.app.media.jobs import MediaJobLedger
from apps.api.app.media.worker import MediaGenerationWorker
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.html_service import HtmlWorkspaceService
from packages.agent_runtime.src.dispatcher import AgentExecutionResult


class StubDispatcher:
    """Minimal HTML dispatcher so the webpage generation path can be exercised."""

    def dispatch(self, request, prompt: str, *, organization_id: str) -> AgentExecutionResult:
        return AgentExecutionResult(agent_kind="html", html="<main>我的网页</main>", teaching_steps=["先确定主题"])


def classroom_manager() -> AssistanceManager:
    manager = AssistanceManager()
    manager.create("class-001", "org-001").teachers = {"teacher-001"}
    manager.open("class-001")
    return manager


def build(tmp_path, monkeypatch) -> tuple[TestClient, dict[str, dict[str, str]], CreativeAssetCatalog]:
    """Test client with an isolated catalog plus one token per role."""
    monkeypatch.setenv("WORK_ARTIFACT_STORAGE_PATH", str(tmp_path / "artifacts"))
    auth = AuthService(users={
        "teacher": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
        "student": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
        "admin": UserRecord("admin-001", "org-001", "organization_admin", hash_password("password")),
        "root": UserRecord("root-001", "org-001", "platform_admin", hash_password("password")),
    })
    catalog = CreativeAssetCatalog(tmp_path / "assets.sqlite3")
    client = TestClient(create_app(
        auth_service=auth,
        creative_asset_catalog=catalog,
        assistance_manager=classroom_manager(),
        html_service=HtmlWorkspaceService(StubDispatcher()),
    ))
    headers: dict[str, dict[str, str]] = {}
    for name in ("teacher", "student", "admin", "root"):
        path = "/auth/admin/login" if name in {"admin", "root"} else "/auth/login"
        token = client.post(path, json={"username": name, "password": "password"}).json()["accessToken"]
        headers[name] = {"Authorization": f"Bearer {token}"}
    return client, headers, catalog


def upload_html(client: TestClient, headers: dict[str, str], filename: str, title: str = "") -> dict:
    """Teacher-side upload of a static .html work."""
    response = client.post(
        "/works/upload",
        headers=headers,
        data={"title": title},
        files={"file": (filename, b"<h1>uploaded</h1>", "text/html")},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_student_created_work_is_marked_as_student_origin(tmp_path, monkeypatch) -> None:
    client, headers, _ = build(tmp_path, monkeypatch)

    created = client.post("/works", headers=headers["student"], json={
        "projectId": "project-001", "kind": "image", "title": "太空小猫", "prompt": "太空小猫",
    })

    assert created.status_code == 200
    work = created.json()
    assert work["origin"] == "student"
    assert work["originRef"] == ""
    # ``is_example`` 是展示标记，不能被 origin 顶替，也不能反过来顶替 origin。
    assert work["isExample"] is False


def test_teacher_upload_is_marked_as_teacher_upload_with_the_original_filename(tmp_path, monkeypatch) -> None:
    client, headers, _ = build(tmp_path, monkeypatch)

    work = upload_html(client, headers["teacher"], "太阳系小网站.html", "太阳系小网站")

    assert work["origin"] == "teacher_upload"
    assert work["originRef"] == "太阳系小网站.html"
    assert work["isExample"] is False
    assert work["projectId"].startswith("upload-")


def test_webpage_generation_is_marked_as_student_origin(tmp_path, monkeypatch) -> None:
    client, headers, catalog = build(tmp_path, monkeypatch)

    generated = client.post("/projects/project-001/html/generate", headers=headers["student"], json={"prompt": "会动的太阳系"})

    assert generated.status_code == 200
    asset = catalog.get(generated.json()["assetId"], "org-001")
    assert asset.origin == "student"
    assert asset.origin_ref == ""
    assert client.get(f"/works/{asset.asset_id}", headers=headers["student"]).json()["origin"] == "student"


def test_media_products_are_marked_as_student_origin(tmp_path, monkeypatch) -> None:
    """Both media write paths — the worker update endpoint and the worker itself."""
    client, headers, _ = build(tmp_path, monkeypatch)
    created = client.post("/media/jobs", headers=headers["student"], json={"kind": "image", "prompt": "太空小猫"})
    job_id = created.json()["jobId"]
    updated = client.post(f"/media/jobs/{job_id}/worker-update", headers=headers["root"], json={
        "state": "succeeded", "progress": 100, "previewUrl": "https://cdn.example.test/cat.png",
    })

    assert updated.status_code == 200
    endpoint_work = client.get(f"/works/{updated.json()['assetId']}", headers=headers["student"]).json()
    assert endpoint_work["origin"] == "student"
    assert endpoint_work["originRef"] == ""

    catalog = CreativeAssetCatalog(tmp_path / "media-worker.sqlite3")
    ledger = MediaJobLedger()
    job = ledger.create("music", "student-001", organization_id="org-001", prompt="小星星", project_id="music-project", lyrics="一闪一闪")
    ledger.start(job.job_id)
    worker = MediaGenerationWorker(ledger, None, catalog, None)
    worker._apply_result(job.job_id, SimpleNamespace(external_task_id="", preview_url="https://cdn.example.test/song.mp3", lyrics="", duration_seconds=18))

    worker_work = catalog.get(ledger.get(job.job_id).asset_id, "org-001")
    assert worker_work.origin == "student"
    assert worker_work.origin_ref == ""
    assert worker_work.kind == "music"


def test_every_write_path_stamps_an_explicit_origin() -> None:
    """守卫：六个写入点都必须显式写 origin，漏一个就会出现「没有来源的作品」。

    改动前的判别方式是两条可以随手改掉的字符串约定（``project_id`` 前缀和
    写死的 prompt 文案），这里用源码级断言把它们换成显式字段，避免以后新增
    写入点忘记标注来源。
    """
    root = Path(__file__).resolve().parents[4]
    expectations = {
        "apps/api/app/projects/asset_routes.py": ['origin="student"', 'origin="teacher_upload"'],
        "apps/api/app/projects/catalog.py": ['origin="student"'],
        "apps/api/app/projects/routes.py": ['upsert_student_webpage('],
        "apps/api/app/media/routes.py": ['origin="student"'],
        "apps/api/app/media/worker.py": ['origin="student"'],
        "apps/api/app/agents/student_routes.py": ['origin="student"'],
    }

    for relative_path, needles in expectations.items():
        source = (root / relative_path).read_text(encoding="utf-8")
        for needle in needles:
            assert needle in source, f"{relative_path} 缺少 {needle}"
    # 教师上传不能再共享一个 project_id。
    upload_source = (root / "apps/api/app/projects/asset_routes.py").read_text(encoding="utf-8")
    assert 'project_id=f"upload-{owner_user_id}"' not in upload_source
    assert 'project_id=f"upload-{uuid.uuid4().hex[:12]}"' in upload_source


def test_showcase_can_filter_by_origin_and_defaults_to_everything(tmp_path, monkeypatch) -> None:
    client, headers, catalog = build(tmp_path, monkeypatch)
    uploaded = upload_html(client, headers["teacher"], "校外参赛作品.html", "校外参赛作品")
    student_work = catalog.create(project_id="project-001", organization_id="org-001", owner_user_id="student-001", kind="image", title="同学的水彩", preview_url="", prompt="水彩")
    catalog._review(uploaded["assetId"], "org-001", "approved", False)
    catalog._review(student_work.asset_id, "org-001", "approved", False)

    everything = client.get("/works/showcase", headers=headers["student"]).json()["works"]
    teacher_only = client.get("/works/showcase?origin=teacher_upload", headers=headers["student"]).json()["works"]
    student_only = client.get("/works/showcase?origin=student", headers=headers["student"]).json()["works"]
    blank_origin = client.get("/works/showcase?origin=", headers=headers["student"]).json()["works"]

    # 不传 origin 时行为与之前一致：两类作品都在。
    assert {work["assetId"] for work in everything} == {uploaded["assetId"], student_work.asset_id}
    assert [work["assetId"] for work in teacher_only] == [uploaded["assetId"]]
    assert teacher_only[0]["origin"] == "teacher_upload"
    assert [work["assetId"] for work in student_only] == [student_work.asset_id]
    assert [work["assetId"] for work in blank_origin] == [work["assetId"] for work in everything]


def test_review_queue_can_filter_by_origin(tmp_path, monkeypatch) -> None:
    client, headers, catalog = build(tmp_path, monkeypatch)
    uploaded = upload_html(client, headers["teacher"], "校外参赛作品.html", "校外参赛作品")
    student_work = catalog.create(project_id="project-001", organization_id="org-001", owner_user_id="student-001", kind="image", title="同学的水彩", preview_url="", prompt="水彩")

    # 三态分离（R05）：审核队列只收「已提交」作品，草稿不得进入。
    # 上传默认已送审（M2），这里只补交学生那件手工创建的作品。
    for asset_id in (uploaded["assetId"], student_work.asset_id):
        if asset_id == uploaded["assetId"]:
            assert uploaded["workState"] == "submitted"
            continue
        submitted = client.post(f"/works/{asset_id}/submit", headers=headers["teacher"])
        assert submitted.status_code == 200
        assert submitted.json()["workState"] == "submitted"

    everything = client.get("/works/review", headers=headers["teacher"]).json()["works"]
    teacher_only = client.get("/works/review?origin=teacher_upload", headers=headers["teacher"]).json()["works"]
    student_only = client.get("/works/review?origin=student", headers=headers["teacher"]).json()["works"]
    blank_origin = client.get("/works/review?origin=", headers=headers["teacher"]).json()["works"]

    assert {work["assetId"] for work in everything} == {uploaded["assetId"], student_work.asset_id}
    assert [work["assetId"] for work in teacher_only] == [uploaded["assetId"]]
    assert [work["assetId"] for work in student_only] == [student_work.asset_id]
    assert {work["assetId"] for work in blank_origin} == {uploaded["assetId"], student_work.asset_id}


def test_two_teacher_uploads_get_different_project_ids(tmp_path, monkeypatch) -> None:
    client, headers, _ = build(tmp_path, monkeypatch)

    first = upload_html(client, headers["teacher"], "第一件.html")
    second = upload_html(client, headers["teacher"], "第二件.html")

    # 原先共用 f"upload-{owner_user_id}"，同一老师的所有上传无法按批次追溯。
    assert first["projectId"] != second["projectId"]
    assert first["projectId"].startswith("upload-") and second["projectId"].startswith("upload-")
    assert first["origin"] == second["origin"] == "teacher_upload"
    assert (first["originRef"], second["originRef"]) == ("第一件.html", "第二件.html")


def test_legacy_upload_rows_are_backfilled_once_and_the_backfill_is_idempotent(tmp_path) -> None:
    path = tmp_path / "assets.sqlite3"
    catalog = CreativeAssetCatalog(path)
    legacy = catalog.create(project_id="upload-legacy", organization_id="org-001", owner_user_id="teacher-001", kind="webpage", title="老上传作品", preview_url="", prompt="教师上传作品")
    assert legacy.origin == "student"  # 迁移前的默认值

    migrated = CreativeAssetCatalog(path)
    first_pass = migrated.get(legacy.asset_id, "org-001")

    # 启发式回填：project_id 以 upload- 开头的行只可能是教师上传。
    assert first_pass.origin == "teacher_upload"
    # 回填只改 origin，其余字段原样保留（老数据没有文件名可填）。
    assert first_pass.origin_ref == ""
    assert first_pass.title == "老上传作品"
    assert first_pass.prompt == "教师上传作品"

    # 幂等：条件里的 origin = 'student' 保证已经改过的行不会再被改写。
    with sqlite3.connect(path) as connection:
        connection.execute("update creative_assets set origin = 'platform' where asset_id = ?", (legacy.asset_id,))
    third = CreativeAssetCatalog(path)
    assert third.get(legacy.asset_id, "org-001").origin == "platform"


def test_legacy_rows_outside_the_upload_prefix_are_not_reclassified(tmp_path) -> None:
    path = tmp_path / "assets.sqlite3"
    catalog = CreativeAssetCatalog(path)
    student_work = catalog.create(project_id="project-legacy", organization_id="org-001", owner_user_id="student-001", kind="image", title="老作品", preview_url="", prompt="老作品")
    # 前缀是锚定的：只有「以 upload- 开头」才算教师上传，出现在中间不算。
    inner_mention = catalog.create(project_id="project-upload-002", organization_id="org-001", owner_user_id="student-001", kind="image", title="名字里带 upload 的作品", preview_url="", prompt="老作品")

    reopened = CreativeAssetCatalog(path)

    assert reopened.get(student_work.asset_id, "org-001").origin == "student"
    assert reopened.get(inner_mention.asset_id, "org-001").origin == "student"


def test_origin_survives_a_reload_and_is_stored_independently_of_is_example(tmp_path) -> None:
    path = tmp_path / "assets.sqlite3"
    catalog = CreativeAssetCatalog(path)
    uploaded = catalog.create(project_id="upload-abc123", organization_id="org-001", owner_user_id="teacher-001", kind="webpage", title="校外作品", preview_url="", prompt="教师上传作品", origin="teacher_upload", origin_ref="校外作品.html")
    catalog.update_metadata(uploaded.asset_id, "org-001", is_example=True)

    reopened = CreativeAssetCatalog(path)
    stored = reopened.get(uploaded.asset_id, "org-001")

    # 两个维度各自独立：作为示例展示，不等于「不是教师上传」。
    assert stored.is_example is True
    assert stored.origin == "teacher_upload"
    assert stored.origin_ref == "校外作品.html"
