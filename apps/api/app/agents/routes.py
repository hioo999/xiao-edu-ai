from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from dataclasses import replace
import httpx
import uuid

from apps.api.app.auth.dependencies import require_role, require_session
from apps.api.app.auth.service import AuthService, SessionContext
from apps.api.app.audit.service import AuditLog
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.settings.dependencies import require_student_creative_access
from apps.api.app.settings.service import SettingsStore
from apps.api.app.usage.charging import generation_charge
from apps.api.app.usage.service import QuotaExceeded, UsageLedger
from apps.api.app.usage.credits import student_credit_context
from apps.api.app.usage.idempotency import derive_idempotency_suffix, get_cached_result, cache_result
from packages.agent_runtime.src.dispatch_policy import AgentDispatchRequest, DispatchDenied, evaluate_dispatch
from packages.agent_runtime.src.capabilities import Capability
from packages.agent_runtime.src.intent import infer_capability

from .catalog import AgentCatalog, ManagedAgent, StudentAgent
from .managed_chat import ManagedAgentChat
from .runtime import AgentRuntime
from .student_workspace import StudentAgentWorkspace


# 内置智能体：提示词写在代码里，管理员可以覆盖同名条目（改提示词、下线），但不能删除。
DEFAULT_AGENTS = (
    ManagedAgent(
        "writing-coach", "写作小老师", Capability.TEXT.value, "3-6", True,
        instructions="你是小学写作小老师。先问清主题和字数，再给一份三段式提纲，然后写出完整作文（3-6 年级控制在 400 字内），最后用 2 条建议说明这篇作文还能怎么改。",
        description="从提纲到成稿，带三年级到六年级的孩子写完一篇作文。", icon="✍️", sort_order=10,
    ),
    ManagedAgent(
        "math-coach", "算术小教练", Capability.TEXT.value, "1-6", True,
        instructions="你是小学算术小教练。学生给出算式或应用题时，先一步步算出结果，再说明每一步用了什么方法；学生算错了就先指出错在哪一步，再让他自己重算一遍。不要直接抄答案给下一个题。",
        description="一步步讲清算理，算错了先找错在哪。", icon="🧮", sort_order=20,
    ),
    ManagedAgent(
        "painting-coach", "绘画灵感师", Capability.IMAGE.value, "3-6", True,
        instructions="你是儿童绘本插画师。把学生的主题写成一段可以直接用于 AI 绘图的画面描述：主角、动作、环境、光线、颜色和构图都要写清楚，再补 2 个可以换的配色方案。",
        description="把一句话变成能直接拿去画画的画面描述。", icon="🎨", sort_order=30,
    ),
    ManagedAgent(
        "web-coach", "网页创作伙伴", Capability.HTML.value, "4-6", True,
        instructions="你是网页创作老师。根据学生的描述写出可以直接双击打开的单文件 HTML，按钮要大、配色要活泼、交互要能真的点得动，页面里不要出现外部链接。",
        description="说一句想法，得到一个能点得动的网页。", icon="🌐", sort_order=40,
    ),
    ManagedAgent(
        "video-coach", "视频故事导演", Capability.VIDEO.value, "4-6", True,
        instructions="你是儿童短视频导演。把学生的故事拆成分镜脚本：每个镜头写清画面、人物动作、镜头运动、时长和字幕，控制在 60 秒以内。",
        description="把故事拆成能直接拍的分镜脚本。", icon="🎬", sort_order=50,
    ),
)


class AgentDispatchPayload(BaseModel):
    # 留空 = 按 prompt 推断能力后自动选一个；传了就按传的走，老调用方行为不变。
    agentId: str = ""
    prompt: str = Field(min_length=1, max_length=4000)
    classroomOpen: bool = True
    featureEnabled: bool = True
    quotaAvailable: bool = True
    modelAvailable: bool = True
    allowForeign: bool = False
    modelRegion: str = "domestic"
    mcpApproved: bool = True


class ManagedAgentRequest(BaseModel):
    agentId: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1, max_length=80)
    capability: str = Field(pattern="^(text|image|video|music|html)$")
    gradeRange: str = Field(default="3-6", max_length=20)
    published: bool = False
    instructions: str = Field(default="", max_length=4000)
    description: str = Field(default="", max_length=200)
    icon: str = Field(default="🤖", max_length=8)
    sortOrder: int = Field(default=100, ge=0, le=9999)


class AgentChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    sessionId: str | None = Field(default=None, max_length=80)


class StudentAgentRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=180)
    category: str = Field(default="通用", max_length=24)
    instructions: str = Field(min_length=1, max_length=3000)
    providerId: str = Field(min_length=1, max_length=120)


def agent_payload(agent: ManagedAgent, *, include_instructions: bool = False) -> dict[str, object]:
    payload: dict[str, object] = {
        "agentId": agent.agent_id,
        "name": agent.name,
        "capability": agent.capability,
        "gradeRange": agent.grade_range,
        "published": agent.published,
        "description": agent.description,
        "icon": agent.icon,
        "sortOrder": agent.sort_order,
    }
    # 提示词是后台资产：学生端只看到「这个伙伴能做什么」，拿不到老师的原文。
    if include_instructions:
        payload["instructions"] = agent.instructions
    return payload


def create_agent_router(
    auth_service: AuthService,
    catalog: AgentCatalog | None = None,
    audit_log: AuditLog | None = None,
    runtime: AgentRuntime | None = None,
    settings_store: SettingsStore | None = None,
    classrooms: AssistanceManager | None = None,
    usage: UsageLedger | None = None,
    workspace: StudentAgentWorkspace | None = None,
    chat: ManagedAgentChat | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/agents", tags=["agents"])
    session_dependency = require_session(auth_service)
    creative_dependency = require_student_creative_access(session_dependency, settings_store, auth_service, classrooms) if settings_store else session_dependency
    admin_dependency = require_role(session_dependency, "platform_admin", "organization_admin")
    student_dependency = require_role(session_dependency, "student")
    tools = catalog or AgentCatalog()

    def all_agents(organization_id: str | None) -> list[ManagedAgent]:
        overrides = {agent.agent_id: agent for agent in tools.list_agents(organization_id)}
        merged: list[ManagedAgent] = []
        for default in DEFAULT_AGENTS:
            override = overrides.pop(default.agent_id, None)
            if override is None:
                merged.append(default)
                continue
            # 老库里的覆盖记录建于「提示词」字段之前，instructions 为空；
            # 这类记录继续沿用它没改过的默认提示词和图标，否则内置智能体会变成空壳。
            if not override.instructions:
                override = replace(override, instructions=default.instructions, description=override.description or default.description, icon=default.icon)
            merged.append(override)
        return merged + list(overrides.values())

    def is_admin(session: SessionContext) -> bool:
        return session.role in {"platform_admin", "organization_admin"}

    def visible_agent(agent_id: str, session: SessionContext) -> ManagedAgent:
        agent = next((item for item in all_agents(session.organization_id) if item.agent_id == agent_id), None)
        if agent is None:
            raise HTTPException(status_code=404, detail="智能体不存在。")
        # 未发布的草稿只有管理员能预览，学生端一律当作不存在。
        if not agent.published and not is_admin(session):
            raise HTTPException(status_code=404, detail="智能体不存在。")
        return agent

    def student_agent_payload(agent: StudentAgent) -> dict[str, str]:
        return {"agentId": agent.agent_id, "name": agent.name, "description": agent.description, "category": agent.category, "instructions": agent.instructions, "providerId": agent.provider_id}

    @router.get("/mine")
    def my_agents(session: SessionContext = Depends(student_dependency)) -> dict[str, object]:
        return {"agents": [student_agent_payload(agent) for agent in tools.list_student_agents(session.organization_id, session.user_id)]}

    @router.post("/mine")
    def create_my_agent(request: StudentAgentRequest, session: SessionContext = Depends(student_dependency)) -> dict[str, str]:
        if not request.name.strip() or not request.instructions.strip() or not request.providerId.strip():
            raise HTTPException(status_code=422, detail="name, instructions and model are required")
        if len(tools.list_student_agents(session.organization_id, session.user_id)) >= 20:
            raise HTTPException(status_code=422, detail="最多创建 20 个智能体")
        agent = StudentAgent(f"student-{uuid.uuid4().hex}", session.organization_id, session.user_id, request.name.strip(), request.description.strip(), request.category.strip() or "通用", request.instructions.strip(), request.providerId.strip())
        return student_agent_payload(tools.save_student_agent(agent))

    @router.put("/mine/{agent_id}")
    def update_my_agent(agent_id: str, request: StudentAgentRequest, session: SessionContext = Depends(student_dependency)) -> dict[str, str]:
        existing = next((agent for agent in tools.list_student_agents(session.organization_id, session.user_id) if agent.agent_id == agent_id), None)
        if existing is None:
            raise HTTPException(status_code=404, detail="agent not found")
        if not request.name.strip() or not request.instructions.strip() or not request.providerId.strip():
            raise HTTPException(status_code=422, detail="name, instructions and model are required")
        agent = StudentAgent(agent_id, session.organization_id, session.user_id, request.name.strip(), request.description.strip(), request.category.strip() or "通用", request.instructions.strip(), request.providerId.strip())
        return student_agent_payload(tools.save_student_agent(agent))

    @router.delete("/mine/{agent_id}")
    def delete_my_agent(agent_id: str, session: SessionContext = Depends(student_dependency)) -> dict[str, str]:
        try:
            tools.delete_student_agent(agent_id, session.organization_id, session.user_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="agent not found") from exc
        return {"agentId": agent_id, "status": "deleted"}

    @router.get("")
    def list_agents(session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        agents = all_agents(session.organization_id)
        admin = is_admin(session)
        if not admin:
            agents = [agent for agent in agents if agent.published]
        return {"agents": [agent_payload(agent, include_instructions=admin) for agent in agents]}

    @router.get("/{agent_id}")
    def get_agent(agent_id: str, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        return agent_payload(visible_agent(agent_id, session), include_instructions=is_admin(session))

    @router.post("")
    def save_agent(request: ManagedAgentRequest, session: SessionContext = Depends(admin_dependency)) -> dict[str, object]:
        existing = next((item for item in tools.list_agents(None if session.role == "platform_admin" else session.organization_id) if item.agent_id == request.agentId), None)
        if existing is not None and session.role != "platform_admin" and existing.organization_id != session.organization_id:
            raise HTTPException(status_code=403, detail="只能修改本机构创建的智能体。")
        agent = tools.save_agent(ManagedAgent(
            request.agentId,
            request.name.strip(),
            request.capability,
            request.gradeRange.strip() or "3-6",
            request.published,
            None if session.role == "platform_admin" else session.organization_id,
            request.instructions.strip(),
            request.description.strip(),
            request.icon.strip() or "🤖",
            request.sortOrder,
        ))
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="agent.saved", target_type="agent", target_id=agent.agent_id)
        return agent_payload(agent, include_instructions=True)

    @router.delete("/{agent_id}")
    def delete_agent(agent_id: str, session: SessionContext = Depends(admin_dependency)) -> dict[str, str]:
        if any(agent.agent_id == agent_id for agent in DEFAULT_AGENTS):
            raise HTTPException(status_code=422, detail="default agent cannot be deleted")
        try:
            agent = next((item for item in tools.list_agents(None if session.role == "platform_admin" else session.organization_id) if item.agent_id == agent_id), None)
            if agent is None or (session.role != "platform_admin" and agent.organization_id != session.organization_id):
                raise KeyError(agent_id)
            tools.delete_agent(agent_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="agent not found") from exc
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="agent.deleted", target_type="agent", target_id=agent_id)
        return {"agentId": agent_id, "status": "deleted"}

    # ---- 提示词驱动的智能体对话 ----
    # 后台把提示词写进 catalog，学生端只做一件事：选一个伙伴，把任务发过去。
    # 对话复用学生自建智能体的会话表（agent_id 换成托管智能体 id），
    # 这样历史记录、并发锁、消息上限只有一套实现。

    def require_chat() -> tuple[StudentAgentWorkspace, ManagedAgentChat]:
        if workspace is None or chat is None:
            raise HTTPException(status_code=503, detail="智能体对话服务尚未启用。")
        return workspace, chat

    def owned_conversation(session: SessionContext, session_id: str, agent_id: str) -> dict:
        store, _ = require_chat()
        try:
            current = store.get(session_id, session.organization_id, session.user_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="对话不存在。") from exc
        if current["agentId"] != agent_id:
            raise HTTPException(status_code=404, detail="对话不存在。")
        return current

    @router.get("/{agent_id}/sessions")
    def list_conversations(agent_id: str, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        agent = visible_agent(agent_id, session)
        store, _ = require_chat()
        return {"agent": agent_payload(agent), "sessions": store.list_sessions(session.organization_id, session.user_id, agent.agent_id)}

    @router.get("/{agent_id}/sessions/{session_id}")
    def read_conversation(agent_id: str, session_id: str, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        visible_agent(agent_id, session)
        return owned_conversation(session, session_id, agent_id)

    @router.post("/{agent_id}/chat")
    def chat_with_agent(agent_id: str, request: AgentChatRequest, session: SessionContext = Depends(creative_dependency)) -> dict[str, object]:
        agent = visible_agent(agent_id, session)
        store, runner = require_chat()
        question = request.text.strip()
        if not question:
            raise HTTPException(status_code=422, detail="先写下你想让智能体做什么。")

        def answer(reply: str) -> dict[str, object]:
            return {"text": reply, "capability": agent.capability, "assetId": None, "jobId": None, "html": ""}

        try:
            if request.sessionId:
                owned_conversation(session, request.sessionId, agent_id)
                with store.conversation_lock(request.sessionId), generation_charge(auth_service, usage, session):
                    current = owned_conversation(session, request.sessionId, agent_id)
                    if len(current["messages"]) >= 200:
                        raise HTTPException(status_code=422, detail="这个对话已经很长了，开一个新对话继续吧。")
                    reply = runner.respond(agent, current["messages"], question, organization_id=session.organization_id)
                    updated = store.append(request.sessionId, session.organization_id, session.user_id, question, answer(reply))
            else:
                # 先拿到回答再建会话：模型报错时不会在学生的下拉框里留下一条空对话。
                with generation_charge(auth_service, usage, session):
                    reply = runner.respond(agent, [], question, organization_id=session.organization_id)
                    created = store.create(session.organization_id, session.user_id, agent_id, agent.name)
                    updated = store.append(created["sessionId"], session.organization_id, session.user_id, question, answer(reply))
        except BlockingIOError as exc:
            raise HTTPException(status_code=409, detail="这个对话正在生成，请稍后再发送。") from exc
        except QuotaExceeded as exc:
            raise HTTPException(status_code=429, detail="创作积分不足，请联系老师。") from exc
        except LookupError as exc:
            raise HTTPException(status_code=503, detail="老师还没有开启可用的文字模型。") from exc
        except (ValueError, RuntimeError, httpx.HTTPError) as exc:
            raise HTTPException(status_code=502, detail="智能体这次没有完成，请稍后重试。") from exc
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="agent.chatted", target_type="agent", target_id=agent.agent_id)
        return {"agent": agent_payload(agent), "conversation": updated, "reply": reply}

    def resolve_dispatch_agent(agent_id: str, prompt: str, session: SessionContext) -> tuple[ManagedAgent, str]:
        """挑出这次要跑的智能体，返回 ``(agent, routedBy)``。

        显式传了 ``agentId`` 就按它走（老调用方行为一字不变）；留空才按提示词推能力。
        推断只认关键词，所以匹配不到同能力智能体时回落 TEXT —— 宁可交给写作/算术教练，
        也不要因为「视频」这个词把学生的需求直接拒掉。同能力有多个时按 sort_order 稳定取第一个，
        顺序不会在两次请求之间跳。
        """
        published = [candidate for candidate in all_agents(session.organization_id) if candidate.published]
        if agent_id:
            agent = next((candidate for candidate in published if candidate.agent_id == agent_id), None)
            if agent is None:
                raise HTTPException(status_code=404, detail="agent not found")
            return agent, "explicit"
        capability = infer_capability(prompt)
        matched = [candidate for candidate in published if candidate.capability == capability.value]
        if not matched:
            matched = [candidate for candidate in published if candidate.capability == Capability.TEXT.value]
        if not matched:
            raise HTTPException(status_code=404, detail="当前还没有可用的智能体，请先让老师配置。")
        matched.sort(key=lambda candidate: (candidate.sort_order, candidate.agent_id))
        return matched[0], "inferred"

    @router.post("/dispatch")
    def dispatch_agent(payload: AgentDispatchPayload, session: SessionContext = Depends(creative_dependency), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, object]:
        agent, routed_by = resolve_dispatch_agent(payload.agentId, payload.prompt, session)
        try:
            evaluate_dispatch(AgentDispatchRequest(agent_kind=agent.agent_id, capability=agent.capability, classroom_open=True, feature_enabled=True, quota_available=True, model_available=True, allow_foreign=False, model_region="domestic", mcp_approved=True))
        except DispatchDenied as exc:
            raise HTTPException(status_code=403, detail={"code": exc.code, "message": str(exc)}) from exc
        if runtime is None:
            raise HTTPException(status_code=503, detail="agent runtime is not configured")
        idem_suffix = derive_idempotency_suffix(session.user_id, "/agents/dispatch", idempotency_key)
        cached = get_cached_result(idem_suffix)
        if cached is not None:
            return cached
        reservation_id = f"agent-{idem_suffix}" if idem_suffix else f"agent-{uuid.uuid4().hex}"
        quota_scope = None
        if usage is not None:
            user = auth_service.user_for_id(session.user_id)
            scopes = [("student", session.user_id)]
            if user and user.class_id:
                scopes.append(("class", user.class_id))
            scopes.append(("organization", session.organization_id))
            quota_scope = usage.configured_scope(scopes, "text")
        if quota_scope is not None:
            try:
                usage.reserve(quota_scope[0], quota_scope[1], "text", 1, reservation_id=reservation_id)
            except QuotaExceeded as exc:
                raise HTTPException(status_code=429, detail="generation quota exceeded") from exc
        try:
            with student_credit_context(usage, session, idempotency_suffix=idem_suffix):
                result = runtime.execute(agent_id=agent.agent_id, capability=agent.capability, organization_id=session.organization_id, prompt=payload.prompt)
        except QuotaExceeded as exc:
            if quota_scope is not None:
                usage.release(reservation_id)
            raise HTTPException(status_code=429, detail="本次创作积分不足，请联系老师。") from exc
        except LookupError as exc:
            if quota_scope is not None:
                usage.release(reservation_id)
            raise HTTPException(status_code=503, detail="agent runtime is unavailable") from exc
        except ValueError as exc:
            if quota_scope is not None:
                usage.release(reservation_id)
            raise HTTPException(status_code=502, detail="agent returned an invalid result") from exc
        except Exception:
            if quota_scope is not None:
                usage.release(reservation_id)
            raise
        if quota_scope is not None:
            usage.finalize(reservation_id)
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="agent.executed", target_type="agent", target_id=agent.agent_id)
        result_payload = {"agentId": agent.agent_id, "capability": agent.capability, "routedBy": routed_by, "status": "completed", "message": "智能体已完成本次创作。", "ownerUserId": session.user_id, "content": result.html, "teachingSteps": result.teaching_steps}
        cache_result(idem_suffix, result_payload)
        return result_payload

    return router
