import sqlite3

import pytest

from apps.api.app.agents.catalog import AgentCatalog, ManagedAgent
from apps.api.app.agents.managed_chat import ManagedAgentChat, compose_agent_prompt


def _agent(**overrides) -> ManagedAgent:
    base = dict(
        agent_id="essay-coach",
        name="写作文智能体",
        capability="text",
        grade_range="3-6",
        published=True,
        instructions="你是小学语文老师，只写记叙文：先列提纲，再写正文，最后给两句修改建议。",
        description="按老师的要求写完一篇记叙文。",
        icon="✍️",
        sort_order=10,
    )
    base.update(overrides)
    return ManagedAgent(**base)


def test_catalog_persists_agent_prompt_and_icon(tmp_path) -> None:
    database = tmp_path / "platform.db"
    AgentCatalog(database).save_agent(_agent())

    restored = AgentCatalog(database).list_agents("org-001")[0]

    assert restored.instructions.startswith("你是小学语文老师")
    assert restored.description == "按老师的要求写完一篇记叙文。"
    assert restored.icon == "✍️"
    assert restored.sort_order == 10


def test_catalog_migrates_legacy_managed_agents_table(tmp_path) -> None:
    # 线上老库的 managed_agents 没有提示词这几列，升级后必须能直接补列读取。
    database = tmp_path / "platform.db"
    with sqlite3.connect(database) as connection:
        connection.execute("create table managed_agents (agent_id text primary key, name text not null, capability text not null, grade_range text not null, published integer not null, organization_id text)")
        connection.execute("insert into managed_agents values ('legacy-coach', '老智能体', 'text', '3-6', 1, null)")

    catalog = AgentCatalog(database)

    legacy = catalog.list_agents(None)[0]
    assert legacy.name == "老智能体"
    assert legacy.instructions == ""
    assert legacy.icon == "🤖"
    catalog.save_agent(_agent())
    assert AgentCatalog(database).list_agents(None)[1].instructions.startswith("你是小学语文老师")


def test_catalog_orders_agents_by_sort_order(tmp_path) -> None:
    catalog = AgentCatalog(tmp_path / "platform.db")
    catalog.save_agent(_agent(agent_id="b-agent", name="乙", sort_order=20))
    catalog.save_agent(_agent(agent_id="a-agent", name="甲", sort_order=5))

    assert [agent.agent_id for agent in catalog.list_agents("org-001")] == ["a-agent", "b-agent"]


def test_prompt_is_decided_by_instructions_and_keeps_history() -> None:
    prompt = compose_agent_prompt(
        _agent(),
        [{"role": "student", "text": "写秋天"}, {"role": "assistant", "text": "好的，先列提纲"}],
        "写一篇 300 字的秋天作文",
    )

    assert "你是小学语文老师" in prompt
    assert "写一篇 300 字的秋天作文" in prompt
    assert "学生：写秋天" in prompt
    assert "智能体：好的，先列提纲" in prompt
    # 提示词只能决定「这个伙伴是谁」，平台的儿童安全底线不能被它关掉。
    assert "不索要真实姓名" in prompt


def test_prompt_without_instructions_falls_back_to_agent_name() -> None:
    prompt = compose_agent_prompt(_agent(instructions="", name="算术小教练", capability="text"), [], "3+5 等于几")

    assert "算术小教练" in prompt
    assert "3+5 等于几" in prompt


def test_output_hint_follows_capability() -> None:
    html_prompt = compose_agent_prompt(_agent(capability="html"), [], "做一个打地鼠小游戏")
    image_prompt = compose_agent_prompt(_agent(capability="image"), [], "画一只会飞的猫")

    assert "单文件 HTML" in html_prompt
    assert "画面描述" in image_prompt


class _StubGateway:
    def __init__(self, content: str = "秋天的树叶黄了。") -> None:
        self.content = content
        self.calls: list[tuple[str, str]] = []

    def generate_text(self, organization_id: str, prompt: str, *, allow_foreign: bool = False):
        self.calls.append((organization_id, prompt))

        class _Result:
            pass

        result = _Result()
        result.content = self.content
        return result


def test_managed_chat_sends_composed_prompt_and_returns_reply() -> None:
    gateway = _StubGateway()
    reply = ManagedAgentChat(gateway).respond(_agent(), [], "写一篇秋天作文", organization_id="org-001")

    assert reply == "秋天的树叶黄了。"
    assert gateway.calls[0][0] == "org-001"
    assert "你是小学语文老师" in gateway.calls[0][1]


def test_managed_chat_rejects_empty_output() -> None:
    with pytest.raises(ValueError):
        ManagedAgentChat(_StubGateway(content="   ")).respond(_agent(), [], "写作文", organization_id="org-001")
