"""``POST /agents/dispatch`` 的意图路由。

规则三条，顺序不能反：
1. 传了 ``agentId`` 就按它走 —— 老调用方的行为必须一字不变；
2. 没传才按提示词推能力，在同机构已发布智能体里挑；
3. 推出来的能力没有对应智能体时回落 TEXT，宁可交给写作教练，也不要因为
   「视频」两个字把学生的需求直接拒掉（生产只配了文字与图片两家供应商）。
"""

from fastapi.testclient import TestClient

from apps.api.app.agents.catalog import AgentCatalog
from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app


class _StubGateway:
    def __init__(self, content: str = "做好了。") -> None:
        self.content = content
        self.prompts: list[str] = []

    def generate_text(self, organization_id: str, prompt: str, **_: object):
        self.prompts.append(prompt)

        class _Result:
            pass

        result = _Result()
        result.content = self.content
        return result


def _client(tmp_path) -> tuple[TestClient, AuthService]:
    service = AuthService(users={
        "student-001": UserRecord("student-001", "org-001", "student", hash_password("student-pass")),
        "admin-001": UserRecord("admin-001", "org-001", "organization_admin", hash_password("admin-pass")),
    })
    application = create_app(auth_service=service, agent_catalog=AgentCatalog(tmp_path / "agents.db"), model_gateway=_StubGateway())
    return TestClient(application), service


def _headers(service: AuthService, username: str, password: str) -> dict[str, str]:
    token, _ = service.create_access_session(service.login(username, password))
    return {"Authorization": f"Bearer {token}"}


def test_infers_capability_and_picks_matching_agent(tmp_path) -> None:
    client, service = _client(tmp_path)
    headers = _headers(service, "student-001", "student-pass")

    response = client.post("/agents/dispatch", headers=headers, json={"prompt": "做一个月球闯关小游戏"})

    assert response.status_code == 200
    body = response.json()
    assert body["capability"] == "html"
    assert body["agentId"] == "web-coach"
    assert body["routedBy"] == "inferred"


def test_explicit_agent_id_still_wins(tmp_path) -> None:
    client, service = _client(tmp_path)
    headers = _headers(service, "student-001", "student-pass")

    # 提示词明显是网页，但调用方指明了算术教练：以调用方为准。
    response = client.post("/agents/dispatch", headers=headers, json={"agentId": "math-coach", "prompt": "做一个网页"})

    assert response.status_code == 200
    assert response.json()["agentId"] == "math-coach"
    assert response.json()["routedBy"] == "explicit"


def test_missing_capability_falls_back_to_text(tmp_path) -> None:
    client, service = _client(tmp_path)
    headers = _headers(service, "student-001", "student-pass")

    # 提示词命中「音乐」，但内置智能体里没有音乐这一档。
    response = client.post("/agents/dispatch", headers=headers, json={"prompt": "写一首关于星星的歌曲"})

    assert response.status_code == 200
    assert response.json()["capability"] == "text"
    assert response.json()["routedBy"] == "inferred"


def test_unknown_explicit_agent_is_404(tmp_path) -> None:
    client, service = _client(tmp_path)
    headers = _headers(service, "student-001", "student-pass")

    response = client.post("/agents/dispatch", headers=headers, json={"agentId": "not-exist", "prompt": "随便写点"})

    assert response.status_code == 404


def test_unpublished_agent_is_never_auto_selected(tmp_path) -> None:
    client, service = _client(tmp_path)
    student = _headers(service, "student-001", "student-pass")
    created = client.post("/agents", headers=_headers(service, "admin-001", "admin-pass"), json={
        "agentId": "html-draft",
        "name": "没发布的网页智能体",
        "capability": "html",
        "gradeRange": "4-6",
        "published": False,
        "instructions": "只写网页。",
        "description": "草稿",
        "icon": "🌐",
        "sortOrder": 1,
    })
    assert created.status_code == 200
    assert created.json()["published"] is False

    response = client.post("/agents/dispatch", headers=student, json={"prompt": "做一个网页"})

    assert response.status_code == 200
    assert response.json()["agentId"] != "html-draft"
