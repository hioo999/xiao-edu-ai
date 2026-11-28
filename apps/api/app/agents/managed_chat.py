"""提示词驱动的托管智能体对话。

后台只设定一段提示词，智能体的身份、范围和输出形式全部由这段提示词决定；
这里负责把提示词、历史对话和学生这次的问题拼成一次模型请求，并把结果取回来。
"""

from __future__ import annotations

from .catalog import ManagedAgent


# 每个智能体共用同一层儿童安全底线，老师写的提示词只负责「这个伙伴是谁、做什么」，
# 不能靠提示词把这些底线关掉。
SAFETY_RULES = """【必须遵守的平台底线】
1. 面向中小学生，用简体中文回答，语气友善、具体、可执行。
2. 不索要真实姓名、住址、电话、学校班级等隐私，不引导学生离开本平台。
3. 遇到暴力、色情、自伤、辱骂或违法内容，温和拒绝，并把话题引回安全的创作方向。
4. 不编造事实；不确定时直接说明不确定，并给出可以查证的方向。
5. 只回答与本智能体任务相关的内容，不跑题、不输出无关广告。"""

# capability 决定「交付物长什么样」，全部以文字形式返回，不触发图片/视频生成任务。
OUTPUT_HINTS = {
    "text": "直接给出可以马上使用的结果，需要时再用短步骤说明。",
    "html": "输出完整的单文件 HTML（内联 CSS/JS），让它双击就能在浏览器打开；不要外部资源，不要解释代码。",
    "image": "输出一段可以直接用于 AI 绘图的画面描述：主体、动作、环境、光线、颜色、构图都要写清楚，不要真的生成图片。",
    "video": "输出一份可以直接拍摄的分镜脚本：镜头、画面、动作、时长、字幕逐条写清楚，不要真的生成视频。",
    "music": "输出完整歌词，分主歌和副歌，标注段落；需要时再补一句曲风与速度建议，不要真的生成音频。",
}

HISTORY_MESSAGE_LIMIT = 8
HISTORY_CHAR_LIMIT = 800


def _history_block(history: list[dict] | None) -> str:
    lines: list[str] = []
    for message in (history or [])[-HISTORY_MESSAGE_LIMIT:]:
        text = str(message.get("text") or message.get("creationPrompt") or "").strip()
        if not text:
            continue
        role = "学生" if message.get("role") == "student" else "智能体"
        lines.append(f"{role}：{text[:HISTORY_CHAR_LIMIT]}")
    return "\n".join(lines)


def compose_agent_prompt(agent: ManagedAgent, history: list[dict] | None, question: str) -> str:
    """把「提示词 + 历史 + 本次问题」拼成一次模型请求。

    提示词为空时不给智能体任何人格，直接按能力兜底，避免出现「什么都能干」的空壳。
    """
    instructions = agent.instructions.strip() or f"你是一位擅长{agent.name}的辅导伙伴，围绕学生的任务给出具体帮助。"
    output_hint = OUTPUT_HINTS.get(agent.capability, OUTPUT_HINTS["text"])
    sections = [
        f"你是「{agent.name}」，由老师创建并设定好能力的学生智能体。",
        "【老师设定的提示词 —— 它决定你的身份、范围、步骤和输出格式】",
        instructions,
        "【输出形式】",
        output_hint,
        SAFETY_RULES,
    ]
    history_block = _history_block(history)
    if history_block:
        sections.extend(["【之前的对话】", history_block])
    sections.extend(["【学生这次的要求】", question.strip(), "现在直接开始，不要说「好的，我来帮你」这类空话。"])
    return "\n\n".join(sections)


class ManagedAgentChat:
    """执行一次智能体对话。只依赖模型网关，方便单测注入假实现。"""

    def __init__(self, gateway) -> None:
        self._gateway = gateway

    def respond(self, agent: ManagedAgent, history: list[dict] | None, question: str, *, organization_id: str) -> str:
        prompt = compose_agent_prompt(agent, history, question)
        generated = self._gateway.generate_text(organization_id, prompt, allow_foreign=True)
        content = (generated.content or "").strip()
        if not content:
            raise ValueError("模型没有返回内容")
        return content
