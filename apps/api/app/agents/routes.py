from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
import uuid

from apps.api.app.auth.dependencies import require_role, require_session
from apps.api.app.auth.service import AuthService, SessionContext
from apps.api.app.audit.service import AuditLog
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.settings.dependencies import require_student_creative_access
from apps.api.app.settings.service import SettingsStore
from apps.api.app.usage.service import QuotaExceeded, UsageLedger
from apps.api.app.usage.credits import student_credit_context
from apps.api.app.usage.idempotency import derive_idempotency_suffix, get_cached_result, cache_result
from packages.agent_runtime.src.dispatch_policy import AgentDispatchRequest, DispatchDenied, evaluate_dispatch
from packages.agent_runtime.src.capabilities import Capability

from .catalog import AgentCatalog, ManagedAgent, StudentAgent
from .runtime import AgentRuntime


DEFAULT_AGENTS = (
    ManagedAgent("writing-coach", "写作小老师", Capability.TEXT.value, "3-6", True),
    ManagedAgent("painting-coach", "绘画灵感师", Capability.IMAGE.value, "3-6", True),
    ManagedAgent("web-coach", "网页创作伙伴", Capability.HTML.value, "4-6", True),
    ManagedAgent("video-coach", "视频故事导演", Capability.VIDEO.value, "4-6", True),
)


class AgentDispatchPayload(BaseModel):
    agentId: str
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


class StudentAgentRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=180)
    category: str = Field(default="通用", max_length=24)
    instructions: str = Field(min_length=1, max_length=3000)
    providerId: str = Field(min_length=1, max_length=120)


def agent_payload(agent: ManagedAgent) -> dict[str, object]:
    return {
        "agentId": agent.agent_id,
        "name": agent.name,
        "capability": agent.capability,
        "gradeRange": agent.grade_range,
        "published": agent.published,
    }


def create_agent_router(
    auth_service: AuthService,
    catalog: AgentCatalog | None = None,
    audit_log: AuditLog | None = None,
    runtime: AgentRuntime | None = None,
    settings_store: SettingsStore | None = None,
    classrooms: AssistanceManager | None = None,
    usage: UsageLedger | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/agents", tags=["agents"])
    session_dependency = require_session(auth_service)
    creative_dependency = require_student_creative_access(session_dependency, settings_store, auth_service, classrooms) if settings_store else session_dependency
    admin_dependency = require_role(session_dependency, "platform_admin", "organization_admin")
    student_dependency = require_role(session_dependency, "student")
    tools = catalog or AgentCatalog()

    def all_agents(organization_id: str | None) -> list[ManagedAgent]:
        overrides = {agent.agent_id: agent for agent in tools.list_agents(organization_id)}
        return [overrides.pop(agent.agent_id, agent) for agent in DEFAULT_AGENTS] + list(overrides.values())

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
        if session.role not in {"platform_admin", "organization_admin"}:
            agents = [agent for agent in agents if agent.published]
        return {"agents": [agent_payload(agent) for agent in agents]}

    @router.post("")
    def save_agent(request: ManagedAgentRequest, session: SessionContext = Depends(admin_dependency)) -> dict[str, object]:
        agent = tools.save_agent(ManagedAgent(request.agentId, request.name, request.capability, request.gradeRange, request.published, None if session.role == "platform_admin" else session.organization_id))
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="agent.saved", target_type="agent", target_id=agent.agent_id)
        return agent_payload(agent)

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

    @router.post("/dispatch")
    def dispatch_agent(payload: AgentDispatchPayload, session: SessionContext = Depends(creative_dependency), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, object]:
        agent = next((candidate for candidate in all_agents(session.organization_id) if candidate.agent_id == payload.agentId and candidate.published), None)
        if agent is None:
            raise HTTPException(status_code=404, detail="agent not found")
        try:
            evaluate_dispatch(AgentDispatchRequest(agent_kind=payload.agentId, capability=agent.capability, classroom_open=True, feature_enabled=True, quota_available=True, model_available=True, allow_foreign=False, model_region="domestic", mcp_approved=True))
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
        result_payload = {"agentId": agent.agent_id, "status": "completed", "message": "智能体已完成本次创作。", "ownerUserId": session.user_id, "content": result.html, "teachingSteps": result.teaching_steps}
        cache_result(idem_suffix, result_payload)
        return result_payload

    return router
