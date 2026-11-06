import io
from pathlib import Path
import zipfile

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.courses.catalog import CourseCatalog
from apps.api.app.courses.exporter import Course, ExportMaterial, LessonBlock, build_offline_html, build_package_zip
from apps.api.app.courses.storage import CourseMaterialStore
from apps.api.app.main import create_app
from apps.api.app.models.registry import ProviderRegistry, SecretVault


def sample_course(**overrides: object) -> Course:
    payload: dict[str, object] = {
        "course_id": "course-001",
        "title": "校园植物观察",
        "blocks": (
            LessonBlock(kind="step", content="先观察一片叶子\n再画下叶脉", authored_by="teacher"),
            LessonBlock(kind="code", content="<button>开始探索</button>", authored_by="teacher"),
        ),
        "summary": "带学生用网页记录校园植物。",
        "lessons": (
            {"lessonId": "lesson-1", "title": "认识叶子", "sortOrder": 0},
            {"lessonId": "lesson-2", "title": "做出网页", "sortOrder": 1},
        ),
        "teacher_script": "逐字稿内容：先问学生见过哪几种叶子。",
        "prompt_examples": ("帮我做一个校园植物网页", "颜色换成嫩绿色"),
        "materials": (),
    }
    payload.update(overrides)
    return Course(**payload)  # type: ignore[arg-type]


def unzip(data: bytes) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(data))


def build_client(tmp_path: Path) -> TestClient:
    users = {
        "teacher-001": UserRecord("teacher-001", "org-001", "teacher", hash_password("teacher-password")),
        "teacher-002": UserRecord("teacher-002", "org-002", "teacher", hash_password("teacher-password")),
    }
    return TestClient(
        create_app(
            AuthService(users),
            ProviderRegistry(SecretVault(Fernet.generate_key())),
            course_material_store=CourseMaterialStore(tmp_path),
            course_catalog=CourseCatalog(),
        )
    )


def teacher_headers(client: TestClient, username: str = "teacher-001") -> dict[str, str]:
    token = client.post("/auth/login", json={"username": username, "password": "teacher-password"}).json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}


def test_offline_html_contains_course_skeleton() -> None:
    html = build_offline_html(sample_course())

    # 文档骨架：UTF-8 声明 + 标题 + 内联样式
    assert html.startswith("<!doctype html>")
    assert '<meta charset="utf-8" />' in html
    assert "<title>校园植物观察</title>" in html
    assert "@media print" in html
    assert "window.print()" in html
    # 课程简介 / 课时目录 / 教学内容
    assert "带学生用网页记录校园植物。" in html
    assert "认识叶子" in html
    assert "做出网页" in html
    assert "先观察一片叶子<br>再画下叶脉" in html
    # 没有任何外链资源
    assert "<script src" not in html
    assert "<link rel=\"stylesheet\"" not in html


def test_teacher_audience_includes_script_student_audience_excludes_it() -> None:
    teacher_html = build_offline_html(sample_course(), audience="teacher")
    student_html = build_offline_html(sample_course(), audience="student")

    assert "逐字稿内容" in teacher_html
    assert "帮我做一个校园植物网页" in teacher_html
    assert "教师备课资料" in teacher_html

    assert "逐字稿内容" not in student_html
    assert "帮我做一个校园植物网页" not in student_html
    assert "教师备课资料" not in student_html
    # 学生版仍然保留公开内容
    assert "带学生用网页记录校园植物。" in student_html


def test_code_block_is_wrapped_in_pre_and_user_content_is_escaped() -> None:
    course = sample_course(
        blocks=(
            LessonBlock(kind="code", content="print(1)\nprint(2)", authored_by="teacher"),
            LessonBlock(kind="text", content="<script>alert(1)</script>", authored_by="teacher"),
        )
    )

    html = build_offline_html(course)

    assert '<pre class="block-code"><code>print(1)\nprint(2)</code></pre>' in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_media_blocks_render_known_schemes_and_drop_javascript_urls() -> None:
    course = sample_course(
        blocks=(
            LessonBlock(kind="image", content="https://cdn.example.com/leaf.png", authored_by="teacher"),
            LessonBlock(kind="video", content="/media/lesson.mp4", authored_by="teacher"),
            LessonBlock(kind="image", content="javascript:alert(1)", authored_by="teacher"),
        )
    )

    html = build_offline_html(course)

    assert '<img src="https://cdn.example.com/leaf.png"' in html
    assert '<video controls preload="metadata" src="/media/lesson.mp4">' in html
    assert 'src="javascript:alert(1)"' not in html
    assert "javascript:alert(1)" in html  # 作为纯文本保留，但不能成为可执行 URL


def test_ai_blocks_are_labelled_for_offline_readers() -> None:
    html = build_offline_html(sample_course(blocks=(LessonBlock(kind="interaction", content="让 AI 改颜色", authored_by="ai"),)))

    assert "让 AI 改颜色" in html
    assert 'class="ai-hint"' in html
    assert "AI 生成内容，需联网核对" in html


def test_materials_are_grouped_by_lesson_and_linked_into_assets() -> None:
    course = sample_course(
        materials=(
            ExportMaterial("leaf.png", b"\x89PNG-fake", "image/png", "lesson-1"),
            ExportMaterial("course-guide.pdf", b"%PDF-1.7 guide", "application/pdf", None),
        )
    )

    html = build_offline_html(course)

    assert '<a href="assets/leaf.png" download="leaf.png">leaf.png</a>' in html
    assert '<a href="assets/course-guide.pdf"' in html
    assert "认识叶子" in html
    assert "整门课程" in html


def test_html_skips_material_section_when_course_has_no_material() -> None:
    html = build_offline_html(sample_course(materials=()))

    assert "课件资源" not in html
    assert "assets/" not in html


def test_zip_contains_index_and_assets_with_identical_bytes() -> None:
    course = sample_course(materials=(ExportMaterial("leaf.png", b"\x89PNG-bytes", "image/png", "lesson-1"),))

    archive = unzip(build_package_zip(course))

    assert sorted(archive.namelist()) == ["assets/leaf.png", "index.html"]
    assert archive.read("assets/leaf.png") == b"\x89PNG-bytes"
    assert "校园植物观察" in archive.read("index.html").decode("utf-8")


def test_zip_renames_duplicate_asset_names_and_keeps_links_in_sync() -> None:
    course = sample_course(
        materials=(
            ExportMaterial("课件.pdf", b"first", "application/pdf", None),
            ExportMaterial("课件.pdf", b"second", "application/pdf", None),
        )
    )

    data = build_package_zip(course)
    archive = unzip(data)
    names = sorted(archive.namelist())
    index = archive.read("index.html").decode("utf-8")

    assert names == ["assets/课件-2.pdf", "assets/课件.pdf", "index.html"]
    assert archive.read("assets/课件.pdf") == b"first"
    assert archive.read("assets/课件-2.pdf") == b"second"
    # 每个实际文件名都能在 HTML 里找到链接，链接不断
    for name in names:
        if name.startswith("assets/"):
            assert f'href="{name}"' in index


def test_zip_handles_courses_without_materials() -> None:
    archive = unzip(build_package_zip(sample_course(materials=())))

    assert archive.namelist() == ["index.html"]
    assert "校园植物观察" in archive.read("index.html").decode("utf-8")


def test_asset_names_strip_dangerous_characters_but_keep_chinese() -> None:
    course = sample_course(materials=(ExportMaterial("../../evil/报告 2024.pdf", b"data", "application/pdf", None),))

    archive = unzip(build_package_zip(course))
    asset_names = [name for name in archive.namelist() if name.startswith("assets/")]

    assert asset_names == ["assets/报告 2024.pdf"]
    assert ".." not in asset_names[0]


def test_export_zip_endpoint_returns_zip(tmp_path: Path) -> None:
    client = build_client(tmp_path)
    headers = teacher_headers(client)
    client.post("/courses", headers=headers, json={"courseId": "course-zip", "title": "海洋创作课", "summary": "认识海洋"})
    client.post("/courses/course-zip/materials", headers=headers, files={"file": ("slides.pdf", b"%PDF-1.7 slides", "application/pdf")})

    response = client.get("/courses/course-zip/export.zip", headers=headers)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    archive = unzip(response.content)
    assert "index.html" in archive.namelist()
    assert "assets/slides.pdf" in archive.namelist()
    assert "海洋创作课" in archive.read("index.html").decode("utf-8")


def test_export_html_endpoint_supports_audience_and_chinese_filename(tmp_path: Path) -> None:
    client = build_client(tmp_path)
    headers = teacher_headers(client)
    client.post("/courses", headers=headers, json={"courseId": "course-html", "title": "海洋创作课", "teacherScript": "逐字稿内容：先讲潮汐。"})

    teacher_response = client.get("/courses/course-html/export.html", headers=headers)
    student_response = client.get("/courses/course-html/export.html?audience=student", headers=headers)

    assert teacher_response.status_code == 200
    assert teacher_response.headers["content-type"].startswith("text/html")
    assert "filename*=UTF-8''" in teacher_response.headers["content-disposition"]
    assert "逐字稿内容" in teacher_response.text
    assert "逐字稿内容" not in student_response.text


def test_export_rejects_unknown_audience(tmp_path: Path) -> None:
    client = build_client(tmp_path)
    headers = teacher_headers(client)
    client.post("/courses", headers=headers, json={"courseId": "course-audience", "title": "权限课"})

    html_response = client.get("/courses/course-audience/export.html?audience=bad", headers=headers)
    zip_response = client.get("/courses/course-audience/export.zip?audience=bad", headers=headers)

    assert html_response.status_code == 422
    assert zip_response.status_code == 422


def test_export_hides_courses_from_other_organization(tmp_path: Path) -> None:
    client = build_client(tmp_path)
    owner_headers = teacher_headers(client, "teacher-002")
    client.post("/courses", headers=owner_headers, json={"courseId": "course-other-org", "title": "别的机构课程"})

    response = client.get("/courses/course-other-org/export.zip", headers=teacher_headers(client, "teacher-001"))

    assert response.status_code == 404


def test_export_survives_a_missing_material_blob(tmp_path: Path) -> None:
    store = CourseMaterialStore(tmp_path)
    client = build_client(tmp_path)
    headers = teacher_headers(client)
    client.post("/courses", headers=headers, json={"courseId": "course-broken", "title": "坏文件课程"})
    client.post("/courses/course-broken/materials", headers=headers, files={"file": ("lost.pdf", b"%PDF-1.7 lost", "application/pdf")})
    Path(store.list_for_course("course-broken", "org-001")[0].path).unlink()

    response = client.get("/courses/course-broken/export.zip", headers=headers)

    assert response.status_code == 200
    assert unzip(response.content).namelist() == ["index.html"]
