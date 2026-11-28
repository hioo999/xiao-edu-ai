from fastapi.testclient import TestClient

from apps.api.app.agents.catalog import AgentCatalog, ManagedAgent
from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app


class _StubGateway:
    """记下真实发给模型的提示词，用来证明智能体行为由后台提示词决定。"""

    def __init__(self, content: str = "秋天的树叶黄了，像一枚枚小邮票。") -> None:
        self.content = content
        self.prompts: list[str] = []

    def generate_text(self, organization_id: str, prompt: str, **_: object):
        self.prompts.append(prompt)

        class _Result:
            pass

        result = _Result()
        result.content = self.content
        return result


def _app(tmp_path, gateway):
    service = AuthService(users={
        "admin-001": UserRecord("admin-001", "org-001", "platform_admin", hash_password("admin-pass")),
        "student-001": UserRecord("student-001", "org-001", "student", hash_password("student-pass")),
    })
    application = create_app(auth_service=service, agent_catalog=AgentCatalog(tmp_path / "agents.db"), model_gateway=gateway)
    return application, service


def _headers(service: AuthService, username: str, password: str) -> dict[str, str]:
    token, _ = service.create_access_session(service.login(username, password))
    return {"Authorization": f"Bearer {token}"}


def test_admin_prompt_becomes_a_usable_agent(tmp_path) -> None:
    gateway = _StubGateway()
    application, service = _app(tmp_path, gateway)
    client = TestClient(application)
    admin = _headers(service, "admin-001", "admin-pass")
    student = _headers(service, "student-001", "student-pass")

    created = client.post("/agents", headers=admin, json={
        "agentId": "essay-coach",
        "name": "写作文智能体",
        "capability": "text",
        "gradeRange": "3-6",
        "published": True,
        "instructions": "你是小学语文老师，只写记叙文，先列提纲。",
        "description": "按老师要求写完一篇记叙文。",
        "icon": "✍️",
        "sortOrder": 5,
    })
    assert created.status_code == 200
    assert created.json()["instructions"].startswith("你是小学语文老师")

    # 学生端只能看到「能做什么」，拿不到后台提示词原文。
    listed = client.get("/agents", headers=student).json()["agents"]
    essay = next(agent for agent in listed if agent["agentId"] == "essay-coach")
    assert essay["icon"] == "✍️"
    assert "instructions" not in essay

    reply = client.post("/agents/essay-coach/chat", headers=student, json={"text": "写一篇关于秋天的作文"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["reply"] == gateway.content
    assert body["conversation"]["messages"][-1]["role"] == "assistant"
    assert "你是小学语文老师" in gateway.prompts[0]
    assert "写一篇关于秋天的作文" in gateway.prompts[0]

    # 继续追问必须复用同一个会话，历史要接着带上。
    follow = client.post("/agents/essay-coach/chat", headers=student, json={
        "text": "把结尾改得温暖一点",
        "sessionId": body["conversation"]["sessionId"],
    })
    assert follow.status_code == 200
    assert len(follow.json()["conversation"]["messages"]) == 4
    assert "写一篇关于秋天的作文" in gateway.prompts[-1]

    sessions = client.get("/agents/essay-coach/sessions", headers=student).json()["sessions"]
    assert len(sessions) == 1


def test_unpublished_agent_is_hidden_from_students(tmp_path) -> None:
    application, service = _app(tmp_path, _StubGateway())
    client = TestClient(application)
    admin = _headers(service, "admin-001", "admin-pass")
    student = _headers(service, "student-001", "student-pass")

    client.post("/agents", headers=admin, json={
        "agentId": "draft-coach", "name": "草稿智能体", "capability": "text",
        "published": False, "instructions": "草稿阶段，还不能给学生用。",
    })

    assert client.get("/agents/draft-coach", headers=student).status_code == 404
    assert client.get("/agents/draft-coach", headers=admin).status_code == 200
    assert all(agent["agentId"] != "draft-coach" for agent in client.get("/agents", headers=student).json()["agents"])


def test_chat_requires_a_prompt_before_use(tmp_path) -> None:
    application, service = _app(tmp_path, _StubGateway())
    client = TestClient(application)
    admin = _headers(service, "admin-001", "admin-pass")
    student = _headers(service, "student-001", "student-pass")

    client.post("/agents", headers=admin, json={
        "agentId": "empty-coach", "name": "空智能体", "capability": "text", "published": True, "instructions": "",
    })

    # 没写提示词也不报 500：按名称兜底，保证学生端不会拿到空壳回答。
    response = client.post("/agents/empty-coach/chat", headers=student, json={"text": "你好"})
    assert response.status_code == 200


def test_legacy_override_inherits_builtin_prompt(tmp_path) -> None:
    # 老库里的内置智能体覆盖记录没有提示词，升级后必须继续沿用内置提示词。
    catalog = AgentCatalog(tmp_path / "agents.db")
    catalog.save_agent(ManagedAgent("writing-coach", "写作小老师", "text", "3-6", True, None, "", "", "🤖", 0))
    application, service = _app(tmp_path, _StubGateway())
    client = TestClient(application)
    admin = _headers(service, "admin-001", "admin-pass")

    writing = next(agent for agent in client.get("/agents", headers=admin).json()["agents"] if agent["agentId"] == "writing-coach")
    assert "小学写作小老师" in writing["instructions"]
    assert writing["icon"] == "✍️"
