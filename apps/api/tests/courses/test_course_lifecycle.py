"""Course lifecycle: frozen publication versions, archiving and work-linked homework."""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, SessionContext, UserRecord, hash_password
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.courses.catalog import CourseCatalog, CourseRecord, course_content_hash
from apps.api.app.courses.learning import LearningStore, submission_payload
from apps.api.app.courses.learning_routes import SubmissionRequest, create_learning_router
from apps.api.app.courses.storage import CourseMaterialStore
from apps.api.app.main import create_app
from apps.api.app.models.registry import ProviderRegistry, SecretVault
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.html_service import HtmlWorkspaceService
from apps.api.app.projects.versioning import current_version
from packages.agent_runtime.src.dispatch_policy import AgentDispatchRequest
from packages.agent_runtime.src.dispatcher import AgentExecutionResult

PASSWORD = "password"
HTML_POLICY = AgentDispatchRequest(
    agent_kind="html",
    capability="text",
    classroom_open=True,
    feature_enabled=True,
    quota_available=True,
    model_available=True,
    allow_foreign=False,
    model_region="domestic",
    mcp_approved=True,
)


class FakeHtmlDispatcher:
    def dispatch(self, request: AgentDispatchRequest, prompt: str, *, organization_id: str) -> AgentExecutionResult:
        return AgentExecutionResult(agent_kind="html", html=f"<main>{prompt}</main>", teaching_steps=["先看例子"])


@pytest.fixture()
def platform(tmp_path) -> SimpleNamespace:
    users = {
        "teacher-001": UserRecord("teacher-001", "org-001", "teacher", hash_password(PASSWORD)),
        "student-001": UserRecord("student-001", "org-001", "student", hash_password(PASSWORD), class_id="class-1"),
        "student-002": UserRecord("student-002", "org-001", "student", hash_password(PASSWORD), class_id="class-1"),
    }
    classrooms = AssistanceManager()
    classrooms.create("class-1", "org-001").teachers = {"teacher-001"}
    assets = CreativeAssetCatalog(tmp_path / "assets.db")
    workspace = HtmlWorkspaceService(FakeHtmlDispatcher())
    client = TestClient(
        create_app(
            auth_service=AuthService(users),
            provider_registry=ProviderRegistry(SecretVault(Fernet.generate_key())),
            assistance_manager=classrooms,
            course_material_store=CourseMaterialStore(tmp_path / "materials"),
            course_catalog=CourseCatalog(tmp_path / "catalog.db"),
            creative_asset_catalog=assets,
            html_service=workspace,
        )
    )
    headers = {}
    for username in ("teacher-001", "student-001", "student-002"):
        token = client.post("/auth/login", json={"username": username, "password": PASSWORD}).json()["accessToken"]
        headers[username] = {"Authorization": f"Bearer {token}"}
    return SimpleNamespace(
        client=client,
        assets=assets,
        html=workspace,
        teacher=headers["teacher-001"],
        student=headers["student-001"],
        other_student=headers["student-002"],
    )


def generate_page(workspace: HtmlWorkspaceService, project_id: str, prompt: str = "做一个网页") -> str:
    """Regenerate a web page project and return the version that just became current."""
    project = workspace.generate(
        project_id=project_id,
        owner_user_id="student-001",
        organization_id="org-001",
        prompt=prompt,
        policy=HTML_POLICY,
    )
    return current_version(project).version_id


def create_course(client: TestClient, headers: dict[str, str], *, title: str = "第一版", course_id: str = "course-1") -> dict[str, Any]:
    response = client.post("/courses", headers=headers, json={"courseId": course_id, "title": title, "blocks": [{"kind": "step", "content": "第一步"}]})
    assert response.status_code == 200, response.text
    return response.json()


def publish(client: TestClient, headers: dict[str, str], *, course_id: str = "course-1", class_id: str = "class-1") -> dict[str, Any]:
    response = client.post(f"/courses/{course_id}/publish", headers=headers, json={"classId": class_id})
    assert response.status_code == 200, response.text
    return response.json()


def edit_course(client: TestClient, headers: dict[str, str], course: dict[str, Any], *, title: str) -> dict[str, Any]:
    response = client.post("/courses", headers=headers, json={**course, "title": title, "published": True})
    assert response.status_code == 200, response.text
    return response.json()


def student_titles(client: TestClient, headers: dict[str, str], *, class_id: str = "class-1") -> list[str]:
    response = client.get(f"/courses/classrooms/{class_id}/published", headers=headers)
    assert response.status_code == 200, response.text
    return [course["title"] for course in response.json()["courses"]]


def test_student_keeps_reading_the_frozen_version_while_teacher_edits(platform: SimpleNamespace) -> None:
    course = create_course(platform.client, platform.teacher, title="第一版")
    published = publish(platform.client, platform.teacher)

    assert published["versionId"]
    assert published["versionNumber"] == 1
    assert student_titles(platform.client, platform.student) == ["第一版"]

    edit_course(platform.client, platform.teacher, course, title="第二版-未发布")

    # 核心断言：老师改内容不会污染已经开课的班级。
    assert student_titles(platform.client, platform.student) == ["第一版"]


def test_republishing_hands_the_new_version_to_the_class(platform: SimpleNamespace) -> None:
    course = create_course(platform.client, platform.teacher, title="第一版")
    first = publish(platform.client, platform.teacher)

    edit_course(platform.client, platform.teacher, course, title="第二版")
    second = publish(platform.client, platform.teacher)

    assert second["versionNumber"] == 2
    assert second["versionId"] != first["versionId"]
    assert student_titles(platform.client, platform.student) == ["第二版"]


def test_publishing_identical_content_reuses_the_same_version(platform: SimpleNamespace) -> None:
    create_course(platform.client, platform.teacher, title="第一版")

    first = publish(platform.client, platform.teacher)
    second = publish(platform.client, platform.teacher)

    assert second["versionId"] == first["versionId"]
    assert second["versionNumber"] == 1
    versions = platform.client.get("/courses/course-1/versions", headers=platform.teacher).json()["versions"]
    assert len(versions) == 1


def test_version_history_is_newest_first_and_omits_course_content(platform: SimpleNamespace) -> None:
    course = create_course(platform.client, platform.teacher, title="第一版")
    publish(platform.client, platform.teacher)
    edit_course(platform.client, platform.teacher, course, title="第二版")
    publish(platform.client, platform.teacher)
    edit_course(platform.client, platform.teacher, course, title="第三版")
    publish(platform.client, platform.teacher)

    versions = platform.client.get("/courses/course-1/versions", headers=platform.teacher).json()["versions"]

    assert [version["versionNumber"] for version in versions] == [3, 2, 1]
    for version in versions:
        assert set(version) == {"versionId", "courseId", "versionNumber", "createdAt", "createdBy"}
        assert "blocks" not in version
        assert "lessons" not in version
    oldest = platform.client.get(f"/courses/course-1/versions/{versions[-1]['versionId']}", headers=platform.teacher).json()
    assert oldest["title"] == "第一版"
    assert oldest["blocks"] == [{"kind": "step", "content": "第一步", "authoredBy": "teacher"}]


def test_restore_rewinds_the_editor_but_not_the_live_class(platform: SimpleNamespace) -> None:
    course = create_course(platform.client, platform.teacher, title="第一版")
    first = publish(platform.client, platform.teacher)
    edit_course(platform.client, platform.teacher, course, title="第二版")
    publish(platform.client, platform.teacher)
    assert student_titles(platform.client, platform.student) == ["第二版"]

    restored = platform.client.post(f"/courses/course-1/versions/{first['versionId']}/restore", headers=platform.teacher)

    assert restored.status_code == 200
    assert restored.json()["title"] == "第一版"
    assert platform.client.get("/courses/course-1", headers=platform.teacher).json()["title"] == "第一版"
    # 还没有重新发布，学生仍在第二版上。
    assert student_titles(platform.client, platform.student) == ["第二版"]


def test_archived_course_blocks_editing_publishing_and_homework(platform: SimpleNamespace) -> None:
    course = create_course(platform.client, platform.teacher, title="结课课程")
    publish(platform.client, platform.teacher)

    archived = platform.client.post("/courses/course-1/archive", headers=platform.teacher)

    assert archived.status_code == 200
    assert archived.json()["archived"] is True
    assert archived.json()["archivedAt"]
    assert archived.json()["published"] is False
    assert student_titles(platform.client, platform.student) == []

    blocked_save = platform.client.post("/courses", headers=platform.teacher, json={**course, "title": "改名"})
    assert blocked_save.status_code == 422
    assert blocked_save.json()["detail"] == "已结课的课程不能再修改"

    blocked_publish = platform.client.post("/courses/course-1/publish", headers=platform.teacher, json={"classId": "class-1"})
    assert blocked_publish.status_code == 422

    blocked_homework = platform.client.post("/learning/courses/course-1/submissions", headers=platform.student, json={"content": "我的作品"})
    assert blocked_homework.status_code == 409
    assert blocked_homework.json()["detail"] == "课程已结课，不能再提交作业"

    # 教师查历史不受影响。
    assert platform.client.get("/learning/courses/course-1/progress", headers=platform.teacher).status_code == 200
    assert platform.client.get("/learning/courses/course-1/submissions", headers=platform.teacher).status_code == 200
    assert platform.client.get("/courses/course-1/versions", headers=platform.teacher).status_code == 200


def test_unarchive_makes_the_course_editable_again(platform: SimpleNamespace) -> None:
    create_course(platform.client, platform.teacher, title="结课课程")
    assert platform.client.post("/courses/course-1/archive", headers=platform.teacher).status_code == 200

    restored = platform.client.post("/courses/course-1/unarchive", headers=platform.teacher)

    assert restored.status_code == 200
    assert restored.json()["archived"] is False
    assert restored.json()["archivedAt"] == ""
    saved = platform.client.post("/courses", headers=platform.teacher, json={"courseId": "course-1", "title": "重新编辑"})
    assert saved.status_code == 200
    assert saved.json()["title"] == "重新编辑"


def test_homework_can_attach_the_students_own_work(platform: SimpleNamespace) -> None:
    asset = platform.assets.create(project_id="project-1", organization_id="org-001", owner_user_id="student-001", kind="webpage", title="我的网页", preview_url="/works/asset-1", prompt="做一个网页")
    create_course(platform.client, platform.teacher, title="作品课")
    publish(platform.client, platform.teacher)

    created = platform.client.post("/learning/courses/course-1/submissions", headers=platform.student, json={"content": "这是我这节课的作品", "assetId": asset.asset_id})

    assert created.status_code == 200, created.text
    assert created.json()["assetId"] == asset.asset_id
    listed = platform.client.get("/learning/me/submissions", headers=platform.student).json()["submissions"]
    assert listed[0]["assetId"] == asset.asset_id
    annotated = platform.client.post(f"/learning/submissions/{created.json()['submissionId']}/annotate", headers=platform.teacher, json={"feedback": "做得好", "status": "reviewed"})
    assert annotated.json()["assetId"] == asset.asset_id


def test_homework_rejects_someone_elses_work(platform: SimpleNamespace) -> None:
    foreign = platform.assets.create(project_id="project-2", organization_id="org-001", owner_user_id="student-002", kind="webpage", title="别人的网页", preview_url="/works/asset-2", prompt="做一个网页")
    create_course(platform.client, platform.teacher, title="作品课")
    publish(platform.client, platform.teacher)

    rejected = platform.client.post("/learning/courses/course-1/submissions", headers=platform.student, json={"content": "借用别人的作品", "assetId": foreign.asset_id})

    assert rejected.status_code == 403
    assert rejected.json()["detail"] == "只能关联自己的作品"


def test_homework_rejects_unknown_work(platform: SimpleNamespace) -> None:
    create_course(platform.client, platform.teacher, title="作品课")
    publish(platform.client, platform.teacher)

    rejected = platform.client.post("/learning/courses/course-1/submissions", headers=platform.student, json={"content": "作品找不到", "assetId": "asset-does-not-exist"})

    assert rejected.status_code == 422
    assert rejected.json()["detail"] == "关联的作品不存在"


def test_bindings_without_a_version_fall_back_to_the_live_course(tmp_path) -> None:
    database = tmp_path / "legacy.db"
    catalog = CourseCatalog(database)
    catalog.save(CourseRecord("course-legacy", "org-001", "teacher-001", "历史课程", "版本表上线前发布的老课程", published=True))
    with sqlite3.connect(database) as connection:
        connection.execute("insert into course_classrooms (course_id, class_id, organization_id, version_id) values (?, ?, ?, '')", ("course-legacy", "class-legacy", "org-001"))

    published = catalog.list_for_class("class-legacy", "org-001")

    assert [(course.course_id, course.title) for course in published] == [("course-legacy", "历史课程")]


def test_content_hash_ignores_publication_state_but_tracks_content() -> None:
    draft = CourseRecord("course-hash", "org-001", "teacher-001", "标题", "简介")
    published = CourseRecord("course-hash", "org-001", "teacher-001", "标题", "简介", published=True)

    assert course_content_hash(draft) == course_content_hash(published)
    assert course_content_hash(draft) != course_content_hash(CourseRecord("course-hash", "org-001", "teacher-001", "标题", "改了简介"))


def open_work_lesson(platform: SimpleNamespace) -> None:
    """One published lesson both students can submit homework to."""
    create_course(platform.client, platform.teacher, title="作品课")
    publish(platform.client, platform.teacher)


def test_submitting_a_web_page_records_the_version_that_was_handed_in(platform: SimpleNamespace) -> None:
    asset = platform.assets.create(project_id="project-web", organization_id="org-001", owner_user_id="student-001", kind="webpage", title="我的网页", preview_url="/works/asset-web", prompt="做一个网页")
    open_work_lesson(platform)
    submitted_version = generate_page(platform.html, "project-web", "做一个海底世界网页")

    created = platform.client.post("/learning/courses/course-1/submissions", headers=platform.student, json={"content": "这是我交的作品", "assetId": asset.asset_id})

    assert created.status_code == 200, created.text
    assert created.json()["assetVersion"] == submitted_version
    assert created.json()["assetVersion"].startswith("ver-")
    assert created.json()["assetOutdated"] is False


def test_work_regenerated_after_submission_keeps_the_stored_version_and_flags_outdated(platform: SimpleNamespace) -> None:
    asset = platform.assets.create(project_id="project-web", organization_id="org-001", owner_user_id="student-001", kind="webpage", title="我的网页", preview_url="/works/asset-web", prompt="做一个网页")
    open_work_lesson(platform)
    first_version = generate_page(platform.html, "project-web", "第一版")
    created = platform.client.post("/learning/courses/course-1/submissions", headers=platform.student, json={"content": "第一版作业", "assetId": asset.asset_id})
    assert created.json()["assetVersion"] == first_version

    newest = generate_page(platform.html, "project-web", "第二版")

    assert newest != first_version
    teacher_view = platform.client.get("/learning/courses/course-1/submissions", headers=platform.teacher).json()["submissions"]
    assert teacher_view[0]["assetVersion"] == first_version, "提交时的版本不能被后来的修改覆盖"
    assert teacher_view[0]["assetOutdated"] is True
    student_view = platform.client.get("/learning/me/submissions", headers=platform.student).json()["submissions"]
    assert student_view[0]["assetVersion"] == first_version
    assert student_view[0]["assetOutdated"] is True


def test_restoring_the_submitted_version_clears_the_outdated_flag(platform: SimpleNamespace) -> None:
    """The flag is derived from the live version, so rewinding the page un-flags it."""
    asset = platform.assets.create(project_id="project-web", organization_id="org-001", owner_user_id="student-001", kind="webpage", title="我的网页", preview_url="/works/asset-web", prompt="做一个网页")
    open_work_lesson(platform)
    first_version = generate_page(platform.html, "project-web", "第一版")
    platform.client.post("/learning/courses/course-1/submissions", headers=platform.student, json={"content": "第一版作业", "assetId": asset.asset_id})
    generate_page(platform.html, "project-web", "第二版")
    assert platform.client.get("/learning/courses/course-1/submissions", headers=platform.teacher).json()["submissions"][0]["assetOutdated"] is True

    platform.html.restore("project-web", "student-001", first_version)

    rewound = platform.client.get("/learning/courses/course-1/submissions", headers=platform.teacher).json()["submissions"]
    assert rewound[0]["assetVersion"] == first_version
    assert rewound[0]["assetOutdated"] is False


def test_single_file_work_has_no_version_and_is_never_outdated(platform: SimpleNamespace) -> None:
    image = platform.assets.create(project_id="project-image", organization_id="org-001", owner_user_id="student-001", kind="image", title="我的插画", preview_url="/works/asset-image", prompt="画一只猫")
    open_work_lesson(platform)

    created = platform.client.post("/learning/courses/course-1/submissions", headers=platform.student, json={"content": "我的插画作业", "assetId": image.asset_id})

    assert created.status_code == 200, created.text
    assert created.json()["assetId"] == image.asset_id
    assert created.json()["assetVersion"] == ""
    assert created.json()["assetOutdated"] is False
    teacher_view = platform.client.get("/learning/courses/course-1/submissions", headers=platform.teacher).json()["submissions"]
    assert teacher_view[0]["assetVersion"] == ""
    assert teacher_view[0]["assetOutdated"] is False


def test_missing_web_page_project_never_blocks_the_submission(platform: SimpleNamespace) -> None:
    asset = platform.assets.create(project_id="project-nothing", organization_id="org-001", owner_user_id="student-001", kind="webpage", title="空项目", preview_url="/works/asset-empty", prompt="做一个网页")
    open_work_lesson(platform)

    created = platform.client.post("/learning/courses/course-1/submissions", headers=platform.student, json={"content": "读不到项目的作品", "assetId": asset.asset_id})

    assert created.status_code == 200, created.text
    assert created.json()["assetVersion"] == ""
    assert created.json()["assetOutdated"] is False


class ExplodingHtmlService:
    """A workspace that cannot resolve the project must not break homework."""

    def get(self, project_id: str, owner_user_id: str):
        raise PermissionError("project owner does not match request owner")


def direct_submit(tmp_path, *, suffix: str, html_service: object) -> dict[str, Any]:
    """Call the submit endpoint with an injected workspace, bypassing create_app."""
    assets = CreativeAssetCatalog(tmp_path / f"assets-{suffix}.db")
    asset = assets.create(project_id="project-web", organization_id="org-001", owner_user_id="student-001", kind="webpage", title="我的网页", preview_url="/works/asset-web", prompt="做一个网页")
    catalog = CourseCatalog(tmp_path / f"catalog-{suffix}.db")
    catalog.save(CourseRecord("course-1", "org-001", "teacher-001", "作品课", "", published=True))
    catalog.publish_to_class("course-1", "class-1", "org-001", actor_id="teacher-001")
    store = LearningStore(tmp_path / f"learning-{suffix}.db")
    auth = AuthService({"student-001": UserRecord("student-001", "org-001", "student", hash_password(PASSWORD), class_id="class-1")})
    router = create_learning_router(auth, catalog, store, creative_assets=assets, html_service=html_service)
    endpoint = next(route.endpoint for route in router.routes if route.name == "submit_homework")
    return endpoint("course-1", SubmissionRequest(content="读不到作品版本的作业", assetId=asset.asset_id), session=SessionContext("student-001", "org-001", "student"))


def test_unreadable_workspace_swallows_the_error_and_stores_no_version(tmp_path) -> None:
    payload = direct_submit(tmp_path, suffix="broken", html_service=ExplodingHtmlService())

    assert payload["assetId"]
    assert payload["assetVersion"] == ""
    assert payload["assetOutdated"] is False


def test_missing_workspace_service_stores_no_version(tmp_path) -> None:
    payload = direct_submit(tmp_path, suffix="none", html_service=None)

    assert payload["assetId"]
    assert payload["assetVersion"] == ""
    assert payload["assetOutdated"] is False


def test_submission_without_attached_work_stays_versionless(platform: SimpleNamespace) -> None:
    open_work_lesson(platform)

    created = platform.client.post("/learning/courses/course-1/submissions", headers=platform.student, json={"content": "纯文字作业"})

    assert created.status_code == 200, created.text
    assert created.json()["assetId"] == ""
    assert created.json()["assetVersion"] == ""
    assert created.json()["assetOutdated"] is False


def test_legacy_submission_rows_without_an_asset_version_still_load(tmp_path) -> None:
    """Rows written before the column existed must survive the migration."""
    database = tmp_path / "legacy-learning.db"
    with sqlite3.connect(database) as connection:
        connection.execute("create table homework_submissions (submission_id text primary key, student_id text not null, course_id text not null, organization_id text not null, content text not null, status text not null, teacher_feedback text not null, submitted_at text not null, reviewed_at text not null, asset_id text not null default '')")
        connection.execute("insert into homework_submissions values ('hw-legacy', 'student-001', 'course-1', 'org-001', '老作业', 'submitted', '', '2024-01-01T00:00:00+00:00', '', 'asset-legacy')")

    store = LearningStore(database)

    legacy = store.get_submission("hw-legacy", "org-001")
    assert legacy.asset_id == "asset-legacy"
    assert legacy.asset_version == ""
    payload = submission_payload(legacy, "project-web-v9")
    assert payload["assetVersion"] == ""
    assert payload["assetOutdated"] is False
    annotated = store.annotate("hw-legacy", "org-001", "补批注")
    assert annotated.asset_version == ""
