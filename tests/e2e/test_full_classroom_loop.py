"""全角色 E2E：一条链跑通「管理员配置 → 教师备课讲课 → 学生创作出成品 →
成品可下载/可展示 → 教师管理学生作品 → 管理员看用量」。

设计要点（先读源码确认过的真实契约）：
* 只新增本文件；共享同一个 ``TestClient`` 与同一个临时 DB。``tests/conftest.py``
  的 autouse fixture 已把 ``PLATFORM_DB_PATH`` 与全部存储根重定向到 ``tmp_path``，
  因此不会碰真实 ``var/platform.db``。
* 模型不用纯内存假网关，而是给真实 ``ModelGateway`` 注入 ``httpx.MockTransport``：
  这样 ``generation_charge`` 里挂上的 ``StudentCreditMeter`` 会被
  ``ModelGateway._openai_compatible`` 真正消费，产生 ``metric=credits`` 的
  ``kind=charge`` 流水（可被 ``/usage/report`` 按机构/班级归因），而不是由测试
  自己伪造一笔账。
* 供应商由管理员在后台 ``POST /models/providers`` 注册；去掉这一步会让学生生成
  直接 503，因此「后台配置」是本链条的承重步骤而非装饰。
* ``/works/{id}/download`` 的 ``Content-Disposition`` 由 ``attachment_disposition``
  无条件携带 ``filename*=UTF-8''``；中文名另用教师上传的示例作品做真实验证。
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app
from apps.api.app.models.gateway import ModelGateway
from apps.api.app.models.registry import ProviderRegistry, SecretVault


pytestmark = pytest.mark.e2e

ORG = "school-ocean"
CLASS_ID = "class-ocean"
COURSE_ID = "course-ocean"
PROJECT_ID = "project-ocean"
PROVIDER_ID = "e2e-ocean-provider"
PASSWORD = "password123"
TEACHER_SCRIPT = "仅教师可见逐字稿：先讲海洋分层，再让学生点击小海龟按钮。"

# 假供应商返回的「成品」网页：单文件、中文、带一个可点击的小游戏按钮。
GENERATED_HTML = (
    '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
    "<title>海洋探险网页作品</title></head><body>"
    "<h1>海洋探险网页作品</h1>"
    "<p>帮小海龟穿过珊瑚礁回到大海。</p>"
    '<button id="dive">开始探险</button>'
    "</body></html>"
)

# 教师上传的中文名示例作品：含一段内联小游戏脚本，下载时字节原样保留。
EXAMPLE_FILENAME = "海洋小游戏范例.html"
EXAMPLE_HTML = (
    '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
    "<title>示例：海洋小游戏</title></head><body>"
    "<h1>示例作品·海洋小游戏</h1>"
    '<button id="play">点我得分</button>'
    "<script>document.getElementById('play').addEventListener('click',"
    "function(){this.textContent='得分 +1';});</script>"
    "</body></html>"
).encode("utf-8")


def _fake_provider_response(request: httpx.Request) -> httpx.Response:
    """替身只负责返回供应商响应；计费仍由真实 ModelGateway 完成。"""

    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": GENERATED_HTML}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 200},
        },
    )


def test_full_classroom_loop_six_stages(tmp_path, monkeypatch) -> None:
    # --- 装配：身份与各服务共用 conftest 指向的同一个临时 platform.db ---
    auth = AuthService(
        users={
            "admin-ocean": UserRecord(
                "admin-ocean", ORG, "organization_admin", hash_password(PASSWORD)
            )
        },
        storage_path=os.environ["PLATFORM_DB_PATH"],
    )
    registry = ProviderRegistry(
        SecretVault(Fernet.generate_key()), storage_path=tmp_path / "model-providers.db"
    )
    gateway = ModelGateway(
        registry,
        httpx.Client(transport=httpx.MockTransport(_fake_provider_response), trust_env=False),
    )
    client = TestClient(
        create_app(auth_service=auth, provider_registry=registry, model_gateway=gateway)
    )

    def login(username: str, *, admin: bool = False) -> dict[str, str]:
        endpoint = "/auth/admin/login" if admin else "/auth/login"
        response = client.post(endpoint, json={"username": username, "password": PASSWORD})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['accessToken']}"}

    # ================= 段 1：管理员配置 =================
    admin = login("admin-ocean", admin=True)

    created_teacher = client.post(
        f"/organizations/{ORG}/staff",
        headers=admin,
        json={"username": "teacher-ocean", "password": PASSWORD, "role": "teacher"},
    )
    assert created_teacher.status_code == 200, created_teacher.text
    teacher_id = created_teacher.json()["userId"]
    assert created_teacher.json()["role"] == "teacher"

    created_class = client.post(
        "/classrooms", headers=admin, json={"classId": CLASS_ID, "teacherIds": [teacher_id]}
    )
    assert created_class.status_code == 200, created_class.text
    assert created_class.json() == {"classId": CLASS_ID, "state": "paused"}

    batch = client.post(
        f"/organizations/{ORG}/students/batch",
        headers=admin,
        json={
            "prefix": "pupil",
            "count": 2,
            "classId": CLASS_ID,
            "initialPassword": PASSWORD,
            "initialCredits": 100,
        },
    )
    assert batch.status_code == 200, batch.text
    students = batch.json()["students"]
    assert len(students) == 2
    # provision_students 里 user_id == username，后续所有 scopeId 复用它。
    student_ids = [item["username"] for item in students]
    assert all(item["classId"] == CLASS_ID for item in students)
    assert all(item["initialCredits"] == 100 for item in students)

    # 后台配置 A：平台设置。断言读回来的字段值，而不是只断言 200。
    settings_body = {
        "displayName": "星芽课堂·海洋实验校",
        "studentHomeEnabled": True,
        "maintenanceMessage": "",
        "showcaseColumns": 5,
        "showcaseRows": 3,
        "showcaseSort": "newest",
        "showcaseKind": "webpage",
        "videoDurationSeconds": 10,
    }
    saved_settings = client.put("/settings", headers=admin, json=settings_body)
    assert saved_settings.status_code == 200, saved_settings.text
    read_settings = client.get("/settings", headers=admin)
    assert read_settings.status_code == 200
    assert read_settings.json() == settings_body
    student_access = client.get("/settings/student-access", headers=admin)
    assert student_access.json()["displayName"] == "星芽课堂·海洋实验校"
    assert student_access.json()["enabled"] is True
    assert student_access.json()["showcaseColumns"] == 5

    # 后台配置 B：模型供应商。学生创作会真正走它，属于承重步骤。
    provider_body = {
        "providerId": PROVIDER_ID,
        "capability": "text",
        "region": "domestic",
        "apiKey": "e2e-test-key",
        "providerKind": "custom",
        "modelId": "e2e-html-model",
        "baseUrl": "https://e2e.invalid/v1",
        "priority": 1,
        "enabled": True,
    }
    registered = client.post("/models/providers", headers=admin, json=provider_body)
    assert registered.status_code == 200, registered.text
    assert registered.json() == {"providerId": PROVIDER_ID, "status": "registered"}
    providers = client.get("/models/providers", headers=admin).json()["providers"]
    matched = [item for item in providers if item["provider_id"] == PROVIDER_ID]
    assert len(matched) == 1
    assert matched[0]["model_id"] == "e2e-html-model"
    assert matched[0]["capability"] == "text"
    assert matched[0]["enabled"] is True
    assert matched[0]["api_key"].startswith("••••")
    assert "e2e-test-key" not in matched[0]["api_key"]
    available = client.get("/models/text/available", headers=admin)
    assert available.status_code == 200
    assert PROVIDER_ID in {item["providerId"] for item in available.json()["models"]}

    # ================= 段 2：教师备课与讲课 =================
    teacher = login("teacher-ocean")
    roster = client.get(f"/organizations/{ORG}/students", headers=teacher, params={"classId": CLASS_ID})
    assert roster.status_code == 200, roster.text
    roster_ids = {item["userId"] for item in roster.json()["students"]}
    # 数据传递①：批量建出的两个学生 id 真的落在教师可见的班级名单里。
    assert set(student_ids) <= roster_ids
    assert all(item["classId"] == CLASS_ID for item in roster.json()["students"])

    saved_course = client.post(
        "/courses",
        headers=teacher,
        json={
            "courseId": COURSE_ID,
            "title": "海洋探险课",
            "summary": "认识海洋分层并创作互动网页",
            "teacherScript": TEACHER_SCRIPT,
            "blocks": [
                {"kind": "text", "content": "观察海洋分层图"},
                {"kind": "step", "content": "写出你的探险主题"},
            ],
            "promptExamples": ["做一个海洋探险小游戏网页"],
            "studentFlow": ["观察", "构思", "生成", "提交"],
            "published": False,
        },
    )
    assert saved_course.status_code == 200, saved_course.text
    assert saved_course.json()["courseId"] == COURSE_ID
    assert saved_course.json()["teacherScript"] == TEACHER_SCRIPT

    material = client.post(
        f"/courses/{COURSE_ID}/materials",
        headers=teacher,
        files={"file": ("课堂导入.txt", "课件补充材料：海洋分层与珊瑚礁。".encode("utf-8"), "text/plain")},
    )
    assert material.status_code == 200, material.text
    material_id = material.json()["materialId"]
    assert material.json()["courseId"] == COURSE_ID
    assert material.json()["size"] > 0
    teacher_materials = client.get(f"/courses/{COURSE_ID}/materials", headers=teacher)
    assert material_id in {item["materialId"] for item in teacher_materials.json()["materials"]}

    published_course = client.post(
        f"/courses/{COURSE_ID}/publish", headers=teacher, json={"classId": CLASS_ID}
    )
    assert published_course.status_code == 200, published_course.text
    version_id = published_course.json()["versionId"]
    assert version_id
    assert published_course.json()["classId"] == CLASS_ID
    assert published_course.json()["status"] == "published"
    assert published_course.json()["versionNumber"] >= 1

    opened = client.post(f"/classrooms/{CLASS_ID}/open", headers=teacher)
    assert opened.status_code == 200, opened.text
    assert opened.json() == {"classId": CLASS_ID, "state": "open"}

    teacher_course = client.get(f"/courses/{COURSE_ID}", headers=teacher)
    assert teacher_course.status_code == 200
    assert teacher_course.json()["teacherScript"] == TEACHER_SCRIPT
    teacher_published = client.get(f"/courses/classrooms/{CLASS_ID}/published", headers=teacher)
    assert any(
        item["courseId"] == COURSE_ID and item.get("teacherScript") == TEACHER_SCRIPT
        for item in teacher_published.json()["courses"]
    )

    # ================= 段 3：学生创作出成品 =================
    student = login(student_ids[0])
    presence = client.post(
        f"/classrooms/{CLASS_ID}/presence",
        headers=student,
        json={"activeFeature": "creation", "taskState": "working", "lessonStep": 2},
    )
    assert presence.status_code == 200, presence.text
    assert presence.json()["studentId"] == student_ids[0]

    student_courses = client.get(f"/courses/classrooms/{CLASS_ID}/published", headers=student)
    assert student_courses.status_code == 200
    visible = [item for item in student_courses.json()["courses"] if item["courseId"] == COURSE_ID]
    # 数据传递②：段 2 发布产生的 courseId 真的到了学生端，且逐字稿被过滤。
    assert len(visible) == 1
    assert visible[0]["title"] == "海洋探险课"
    assert "teacherScript" not in visible[0]

    student_materials = client.get(
        f"/courses/classrooms/{CLASS_ID}/published/{COURSE_ID}/materials", headers=student
    )
    assert student_materials.status_code == 200
    # 数据传递③：教师上传的材料 materialId 学生端也读得到。
    assert material_id in {item["materialId"] for item in student_materials.json()["materials"]}

    balance_before = client.get("/usage/credits/mine", headers=student)
    assert balance_before.status_code == 200
    assert balance_before.json()["configured"] is True
    credits_before = balance_before.json()["balance"]

    generated = client.post(
        f"/projects/{PROJECT_ID}/html/generate",
        headers=student,
        json={"prompt": "做一个海洋探险小游戏网页"},
    )
    assert generated.status_code == 200, generated.text
    work_id = generated.json()["assetId"]
    assert work_id and work_id.startswith("asset-")
    html_doc = generated.json()["currentVersion"]["html"]
    assert html_doc.startswith("<!doctype html>")
    assert "海洋探险网页作品" in html_doc
    assert "开始探险" in html_doc

    # 成品真的落盘：在 WORK_ARTIFACT_STORAGE_PATH 里找到该 asset 的字节文件。
    artifact_root = Path(os.environ["WORK_ARTIFACT_STORAGE_PATH"])
    artifact_files = sorted(artifact_root.glob(f"{work_id}-*"))
    assert artifact_files, f"成品未落盘到 {artifact_root}"
    assert artifact_files[0].read_bytes() == html_doc.encode("utf-8")

    mine = client.get("/works/mine", headers=student)
    assert mine.status_code == 200
    mine_ids = {item["assetId"] for item in mine.json()["works"]}
    # 数据传递④：generate 自动创建的 assetId 就是学生「我的作品」里那一条。
    assert work_id in mine_ids
    mine_work = next(item for item in mine.json()["works"] if item["assetId"] == work_id)
    assert mine_work["ownerUserId"] == student_ids[0]
    assert mine_work["kind"] == "webpage"
    assert mine_work["origin"] == "student"

    submission = client.post(
        f"/learning/courses/{COURSE_ID}/submissions",
        headers=student,
        json={"content": "我用 AI 做了一个海洋探险网页，请老师点评。", "assetId": work_id},
    )
    assert submission.status_code == 200, submission.text
    submission_id = submission.json()["submissionId"]
    # 数据传递⑤：作业提交关联的就是刚生成的那条作品。
    assert submission.json()["assetId"] == work_id

    # ================= 段 4：成品可下载、可展示 =================
    download = client.get(f"/works/{work_id}/download", headers=student)
    assert download.status_code == 200, download.text
    assert download.content
    assert download.content == html_doc.encode("utf-8")
    assert "filename*=UTF-8''" in download.headers["content-disposition"]

    # 中文名场景：教师上传中文名示例作品，验证 RFC 5987 编码不会把下载打成 500。
    uploaded = client.post(
        "/works/upload",
        headers=teacher,
        files={"file": (EXAMPLE_FILENAME, EXAMPLE_HTML, "text/html")},
        data={"title": "示例：海洋小游戏"},
    )
    assert uploaded.status_code == 200, uploaded.text
    example_id = uploaded.json()["assetId"]
    assert uploaded.json()["artifact"]["filename"] == EXAMPLE_FILENAME
    example_download = client.get(f"/works/{example_id}/download", headers=teacher)
    assert example_download.status_code == 200
    assert example_download.content == EXAMPLE_HTML
    disposition = example_download.headers["content-disposition"]
    assert "filename*=UTF-8''" in disposition
    assert EXAMPLE_FILENAME not in disposition
    assert quote(EXAMPLE_FILENAME, safe="") in disposition
    assert b"addEventListener" in example_download.content  # 小游戏成品仍在

    marked = client.put(f"/works/{example_id}/metadata", headers=teacher, json={"isExample": True})
    assert marked.status_code == 200, marked.text
    assert marked.json()["isExample"] is True
    example_review = client.post(
        f"/works/{example_id}/review", headers=teacher, json={"state": "approved"}
    )
    assert example_review.status_code == 200
    assert example_review.json()["reviewState"] == "approved"

    work_review = client.post(
        f"/works/{work_id}/review", headers=teacher, json={"state": "approved"}
    )
    assert work_review.status_code == 200, work_review.text
    assert work_review.json()["reviewState"] == "approved"
    featured = client.post(
        f"/works/{work_id}/review", headers=admin, json={"state": "approved", "featured": True}
    )
    assert featured.status_code == 200
    assert featured.json()["featured"] is True

    showcase = client.get("/works/showcase", headers=student)
    assert showcase.status_code == 200
    works = showcase.json()["works"]
    showcase_ids = {item["assetId"] for item in works}
    # 数据传递⑥：展示墙里那条就是第 3 步生成的 assetId；示例作品仍在展示。
    assert work_id in showcase_ids
    assert example_id in showcase_ids
    example_row = next(item for item in works if item["assetId"] == example_id)
    assert example_row["isExample"] is True
    assert example_row["origin"] == "teacher_upload"

    # ================= 段 5：教师管理学生作品 =================
    review_queue = client.get("/works/review", headers=teacher, params={"origin": "student"})
    assert review_queue.status_code == 200
    # 数据传递⑦：教师在待审列表里能看到第 3 步那条作品。
    assert work_id in {item["assetId"] for item in review_queue.json()["works"]}

    class_roster = client.get(f"/classrooms/{CLASS_ID}/students", headers=teacher)
    assert class_roster.status_code == 200
    # 数据传递⑧：课堂在线名单里是上一步报过到的那个真实学生 id。
    assert student_ids[0] in {item["studentId"] for item in class_roster.json()["students"]}

    comment_body = "海洋主题很有创意，按钮互动做得很棒！"
    comment = client.post(f"/works/{work_id}/comments", headers=teacher, json={"body": comment_body})
    assert comment.status_code == 200, comment.text
    assert comment.json()["body"] == comment_body
    assert comment.json()["authorRole"] == "teacher"
    student_comments = client.get(f"/works/{work_id}/comments", headers=student)
    assert student_comments.status_code == 200
    assert any(
        item["body"] == comment_body and item["authorRole"] == "teacher"
        for item in student_comments.json()["comments"]
    )

    feedback = "作品已收到，配色再明亮一些会更好。"
    annotated = client.post(
        f"/learning/submissions/{submission_id}/annotate",
        headers=teacher,
        json={"feedback": feedback, "status": "reviewed"},
    )
    assert annotated.status_code == 200, annotated.text
    assert annotated.json()["teacherFeedback"] == feedback
    my_submissions = client.get("/learning/me/submissions", headers=student)
    assert any(
        item["submissionId"] == submission_id and item["teacherFeedback"] == feedback
        for item in my_submissions.json()["submissions"]
    )

    # ================= 段 6：管理员看用量 =================
    credits_after = client.get("/usage/credits/mine", headers=student)
    assert credits_after.status_code == 200
    # 真实扣费：这次 HTML 生成把学生的 credits 余额打下去了。
    assert credits_after.json()["balance"] < credits_before

    entries = client.get(
        "/usage/entries",
        headers=admin,
        params={"scope": "student", "scopeId": student_ids[0], "metric": "credits"},
    )
    assert entries.status_code == 200, entries.text
    charges = [item for item in entries.json()["entries"] if item["kind"] == "charge"]
    assert charges, "第 3 步的 HTML 生成没有产生 charge 记账"
    charge = charges[0]
    assert charge["amount"] < 0
    # 真实 meter 产生的预留 id（ModelGateway._openai_compatible → reserve_text）。
    assert charge["reservationId"].startswith("text-credit-")
    assert charge["scopeId"] == student_ids[0]

    org_report = client.get(
        "/usage/report", headers=admin, params={"scope": "organization", "scopeId": ORG}
    )
    assert org_report.status_code == 200, org_report.text
    assert org_report.json()["total"]["charged"] > 0
    # 按班级归因：机构报表的行 key 就是段 1 建出的班级。
    assert any(row["key"] == CLASS_ID for row in org_report.json()["rows"])

    class_report = client.get(
        "/usage/report",
        headers=admin,
        params={"scope": "class", "scopeId": CLASS_ID, "groupBy": "student"},
    )
    assert class_report.status_code == 200, class_report.text
    assert class_report.json()["total"]["charged"] > 0
    # 按学生归因：班级报表里能定位到真正创作的那个学生。
    assert any(row["key"] == student_ids[0] for row in class_report.json()["rows"])
