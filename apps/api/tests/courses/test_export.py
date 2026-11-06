from apps.api.app.courses.exporter import Course, LessonBlock, export_offline_html


def test_course_export_keeps_teacher_content_and_marks_online_ai_features() -> None:
    course = Course(
        course_id="course-001",
        title="我的第一个网页",
        blocks=(
            LessonBlock(kind="text", content="先观察网页结构", authored_by="teacher"),
            LessonBlock(kind="code", content="<button>开始</button>", authored_by="teacher"),
            LessonBlock(kind="interaction", content="让 AI 帮你修改颜色", authored_by="ai"),
        ),
    )

    html = export_offline_html(course)

    assert "先观察网页结构" in html
    # 代码块现在会被转义后放进 <pre><code>，避免把学员内容当成标签执行。
    assert "&lt;button&gt;开始&lt;/button&gt;" in html
    assert "<pre class=\"block-code\"><code>" in html
    assert "AI 生成内容，需联网核对" in html
