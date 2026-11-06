from packages.agent_runtime.src.dispatcher import AgentExecutionResult
from packages.agent_runtime.src.dispatch_policy import AgentDispatchRequest

from apps.api.app.projects.html_service import HtmlWorkspaceService
from apps.api.app.projects.design_protocol import DESIGN_AGENT_PROTOCOL, design_quality_issues


def test_design_agent_protocol_requires_eight_dimension_self_review() -> None:
    for dimension in ("字体排版", "留白节奏", "视觉层级", "色彩系统", "动效", "微交互", "响应式布局", "原创性"):
        assert dimension in DESIGN_AGENT_PROTOCOL
    assert "反复迭代" in DESIGN_AGENT_PROTOCOL
    assert "最多进行 3 轮修订" in DESIGN_AGENT_PROTOCOL


def test_design_quality_gate_checks_complete_documents() -> None:
    assert design_quality_issues("<main>test</main>") == []
    issues = design_quality_issues("<!doctype html><html><body><h1>标题</h1></body></html>")
    assert "missing responsive viewport" in issues
    assert "missing inline style system" in issues
    assert "missing responsive breakpoint" in issues


class FakeDispatcher:
    def dispatch(self, request: AgentDispatchRequest, prompt: str, *, organization_id: str) -> AgentExecutionResult:
        return AgentExecutionResult(
            agent_kind="html",
            html=f"<main>{prompt}</main>",
            teaching_steps=["先确定页面主题", "再检查互动按钮"],
        )


def test_html_service_dispatches_and_saves_sanitized_version() -> None:
    service = HtmlWorkspaceService(FakeDispatcher())

    project = service.generate(
        project_id="project-001",
        owner_user_id="student-001",
        organization_id="org-001",
        prompt="做一个海底世界网页",
        policy=AgentDispatchRequest(
            agent_kind="html",
            capability="text",
            classroom_open=True,
            feature_enabled=True,
            quota_available=True,
            model_available=True,
            allow_foreign=False,
            model_region="domestic",
            mcp_approved=True,
        ),
    )

    assert project.current_version_id == project.versions[0].version_id
    assert project.versions[0].html == "<main>做一个海底世界网页</main>"
    assert project.versions[0].teaching_steps[0] == "先确定页面主题"


def test_regenerating_preserves_review_state_of_earlier_versions(tmp_path) -> None:
    """S4 增量 upsert 守卫（I7）：审核通过版本 A 后继续生成草稿版本 B，A 的审核态不被抹掉。"""
    import sqlite3

    from apps.api.app.projects.html_service import HtmlWorkspaceService

    storage = tmp_path / "html.sqlite3"
    policy = AgentDispatchRequest(
        agent_kind="html", capability="text", classroom_open=True, feature_enabled=True,
        quota_available=True, model_available=True, allow_foreign=False, model_region="domestic", mcp_approved=True,
    )

    # 第一次生成 -> 版本 A
    service = HtmlWorkspaceService(FakeDispatcher(), storage)
    project = service.generate(project_id="p-regen", owner_user_id="student-001", organization_id="org-001", prompt="第一版", policy=policy)
    version_a = project.versions[0].version_id

    # 模拟审核通过：直接在库里把 A 标记为 approved
    with sqlite3.connect(storage) as connection:
        connection.execute("update html_versions set review_state='approved', reviewed_at='2026-11-07T00:00:00+00:00' where version_id=?", (version_a,))

    # 第二次生成 -> 版本 B（草稿），触发增量 upsert
    service2 = HtmlWorkspaceService(FakeDispatcher(), storage)
    project2 = service2.generate(project_id="p-regen", owner_user_id="student-001", organization_id="org-001", prompt="第二版", policy=policy)

    # 重新加载，校验 A 的审核态仍在、B 为新增且未审
    with sqlite3.connect(storage) as connection:
        connection.row_factory = sqlite3.Row
        rows = {row["version_id"]: row for row in connection.execute("select * from html_versions").fetchall()}
    assert version_a in rows
    assert rows[version_a]["review_state"] == "approved"
    version_b = project2.versions[-1].version_id
    assert version_b != version_a
    assert rows[version_b]["review_state"] == ""
