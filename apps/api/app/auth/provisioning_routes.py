from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .dependencies import require_role, require_session
from .service import AuthService, SessionContext
from apps.api.app.audit.service import AuditLog
from apps.api.app.classrooms.assistance import AssistanceManager
from .access import TeachingAccess
from .provision_batches import ProvisionBatchStore
from .staff_lifecycle import StaffLifecycle, normalize_account_expiry
from apps.api.app.usage.service import UsageLedger
from apps.api.app.media.jobs import MediaJobLedger, JobState


class BatchProvisionRequest(BaseModel):
    prefix: str
    count: int
    classId: str
    initialPassword: str
    initialCredits: int = Field(default=100, ge=0, le=1000000)
    expiresAt: datetime | None = None


class StudentAccountRequest(BaseModel):
    username: str
    password: str
    classId: str = ""
    initialCredits: int = Field(default=100, ge=0, le=1000000)
    expiresAt: datetime | None = None


class ResetPasswordRequest(BaseModel):
    password: str


class AccountStateRequest(BaseModel):
    enabled: bool


class AccountExpiryRequest(BaseModel):
    expiresAt: datetime | None = None


class StaffAccountRequest(BaseModel):
    username: str
    password: str
    role: str
    expiresAt: datetime | None = None


class StaffBatchRequest(BaseModel):
    prefix: str = Field(min_length=1, max_length=32)
    count: int = Field(ge=1, le=50)
    password: str = Field(min_length=8, max_length=120)
    role: str = "teacher"
    expiresAt: datetime | None = None


class BulkAccountStateRequest(BaseModel):
    usernames: list[str]
    enabled: bool


class BulkAccountExpiryRequest(BaseModel):
    usernames: list[str]
    expiresAt: datetime | None = None


def create_provisioning_router(auth_service: AuthService, audit_log: AuditLog | None = None, classrooms: AssistanceManager | None = None, staff_lifecycle: StaffLifecycle | None = None, usage: UsageLedger | None = None, media: MediaJobLedger | None = None, provision_batches: ProvisionBatchStore | None = None) -> APIRouter:
    router = APIRouter(prefix="/organizations", tags=["students"])
    session_dependency = require_session(auth_service)
    staff_dependency = require_role(
        session_dependency,
        "platform_admin",
        "organization_admin",
        "teacher",
    )
    account_admin_dependency = require_role(session_dependency, "platform_admin", "organization_admin")
    access = TeachingAccess(auth_service, classrooms)
    lifecycle = staff_lifecycle or StaffLifecycle(auth_service, classrooms)

    def require_student_username(organization_id: str, username: str) -> None:
        if not any(name == username and user.role == "student" for name, user in auth_service.users_for_organization(organization_id)):
            raise HTTPException(status_code=404, detail="student not found")

    @router.get("/{organization_id}/staff")
    def list_staff(organization_id: str, session: SessionContext = Depends(account_admin_dependency)) -> dict[str, object]:
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        return {
            "staff": [
                {
                    "username": username,
                    "userId": user.user_id,
                    "organizationId": user.organization_id,
                    "role": user.role,
                    "enabled": user.enabled,
                    "expiresAt": user.expires_at.isoformat() if user.expires_at else None,
                }
                for username, user in auth_service.users_for_organization(organization_id)
                if user.role in {"teacher", "organization_admin"}
            ]
        }

    @router.get("/{organization_id}/staff/expiring")
    def expiring_staff(
        organization_id: str,
        days: int = Query(default=7, ge=1, le=90),
        session: SessionContext = Depends(account_admin_dependency),
    ) -> dict[str, object]:
        """Return enabled staff whose account expires within the alert window.

        The endpoint is intentionally read-only so the admin dashboard can show
        an actionable warning before an account becomes unable to teach.
        """
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        now = datetime.now(timezone.utc)
        cutoff = now.timestamp() + days * 86400
        result: list[dict[str, object]] = []
        for username, user in auth_service.users_for_organization(organization_id):
            if user.role not in {"teacher", "organization_admin"} or not user.enabled or not user.expires_at:
                continue
            expiry = user.expires_at.astimezone(timezone.utc)
            if expiry.timestamp() <= now.timestamp() or expiry.timestamp() > cutoff:
                continue
            result.append({
                "username": username,
                "userId": user.user_id,
                "role": user.role,
                "expiresAt": expiry.isoformat(),
                "daysRemaining": max(0, (expiry - now).days),
                "pendingTaskCount": len([job for job in media.list_for_owner(user.user_id, organization_id) if job.state in {JobState.QUEUED, JobState.RUNNING}]) if media else 0,
            })
        result.sort(key=lambda item: str(item["expiresAt"]))
        return {"days": days, "staff": result}

    @router.post("/{organization_id}/staff")
    def create_staff(organization_id: str, request: StaffAccountRequest, session: SessionContext = Depends(account_admin_dependency)) -> dict[str, object]:
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        if request.role not in {"teacher", "organization_admin"}:
            raise HTTPException(status_code=422, detail="unsupported staff role")
        expires_at = normalize_account_expiry(request.expiresAt)
        try:
            user = auth_service.create_staff_user(username=request.username, password=request.password, organization_id=organization_id, role=request.role, expires_at=expires_at)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if audit_log:
            audit_log.record(organization_id=organization_id, actor_id=session.user_id, action="staff.created", target_type="staff", target_id=request.username)
        return {"username": request.username.strip(), "userId": user.user_id, "role": user.role, "expiresAt": user.expires_at.isoformat() if user.expires_at else None}

    @router.post("/{organization_id}/staff/batch")
    def batch_create_staff(organization_id: str, request: StaffBatchRequest, session: SessionContext = Depends(account_admin_dependency)) -> dict[str, object]:
        """一次建多位老师：前缀 + 序号，撞名自动跳过，逐个返回成功与失败原因。

        原先批量只有学生账号，老师要一个一个填表单；开学前给一个年级配十位老师，
        管理员得重复十次同样的操作。
        """
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        if request.role not in {"teacher", "organization_admin"}:
            raise HTTPException(status_code=422, detail="unsupported staff role")
        expires_at = normalize_account_expiry(request.expiresAt)
        existing = {username for username, _ in auth_service.users_for_organization(organization_id)}
        created: list[dict[str, object]] = []
        failed: list[dict[str, str]] = []
        serial = 1
        while len(created) < request.count:
            username = f"{request.prefix.strip()}-{serial:02d}"
            serial += 1
            if username in existing:
                if serial > request.count + 200:
                    failed.append({"username": username, "reason": "连续撞名过多，请换一个前缀"})
                    break
                continue
            try:
                user = auth_service.create_staff_user(username=username, password=request.password, organization_id=organization_id, role=request.role, expires_at=expires_at)
            except ValueError as exc:
                failed.append({"username": username, "reason": str(exc)})
                continue
            existing.add(username)
            created.append({"username": username, "userId": user.user_id, "role": user.role, "initialPassword": request.password})
        if audit_log:
            audit_log.record(organization_id=organization_id, actor_id=session.user_id, action="staff.batch_created", target_type="organization", target_id=organization_id)
        return {"staff": created, "failed": failed, "requested": request.count}

    @router.post("/{organization_id}/accounts/bulk-state")
    def bulk_account_state(organization_id: str, request: BulkAccountStateRequest, session: SessionContext = Depends(account_admin_dependency)) -> dict[str, int]:
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        with lifecycle.lock:
            known = {username for username, _ in auth_service.users_for_organization(organization_id)}
            for username in dict.fromkeys(request.usernames):
                if username in known:
                    lifecycle.validate_change(organization_id, username, session, deactivating=not request.enabled)
            changed = auth_service.set_enabled_bulk(request.usernames, organization_id, request.enabled)
            if not request.enabled:
                for username, user in auth_service.users_for_organization(organization_id):
                    if username in request.usernames:
                        lifecycle.revoke_assistance(user.user_id)
        if audit_log:
            audit_log.record(organization_id=organization_id, actor_id=session.user_id, action="accounts.bulk_state_changed", target_type="organization", target_id=organization_id)
        return {"changed": changed}

    @router.post("/{organization_id}/accounts/bulk-expiry")
    def bulk_account_expiry(organization_id: str, request: BulkAccountExpiryRequest, session: SessionContext = Depends(account_admin_dependency)) -> dict[str, int]:
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        expires_at = normalize_account_expiry(request.expiresAt)
        with lifecycle.lock:
            known = {username for username, _ in auth_service.users_for_organization(organization_id)}
            deactivating = expires_at is not None and expires_at <= datetime.now(timezone.utc)
            for username in dict.fromkeys(request.usernames):
                if username in known:
                    lifecycle.validate_change(organization_id, username, session, deactivating=deactivating)
            changed = auth_service.set_expiry_bulk(request.usernames, organization_id, expires_at)
            if deactivating:
                for username, user in auth_service.users_for_organization(organization_id):
                    if username in request.usernames:
                        lifecycle.revoke_assistance(user.user_id)
        if audit_log:
            audit_log.record(organization_id=organization_id, actor_id=session.user_id, action="accounts.bulk_expiry_changed", target_type="organization", target_id=organization_id)
        return {"changed": changed}

    @router.post("/{organization_id}/students")
    def create_student(
        organization_id: str,
        request: StudentAccountRequest,
        session: SessionContext = Depends(staff_dependency),
    ) -> dict[str, object]:
        """单个补建插班生账号；批量生成继续走 /students/batch。"""
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        if session.role == "teacher":
            access.require_classroom(session, request.classId)
        expires_at = normalize_account_expiry(request.expiresAt)
        try:
            user = auth_service.create_student_user(
                username=request.username,
                password=request.password,
                organization_id=organization_id,
                class_id=request.classId,
                expires_at=expires_at,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        username = request.username.strip()
        if usage is not None:
            usage.set_limit("student", username, "credits", request.initialCredits)
            usage.record_initial_grant("student", username, "credits", request.initialCredits, actor_id=session.user_id)
        # 班级两个真相源：账号 class_id 与成员关系一起写，避免又造出悬挂归属。
        if request.classId.strip() and classrooms is not None:
            classrooms.enroll_student(user.user_id, organization_id, request.classId.strip(), reason="单个开户")
        if audit_log:
            audit_log.record(organization_id=organization_id, actor_id=session.user_id, action="student.created", target_type="student", target_id=user.user_id)
        return {"username": username, "userId": user.user_id, "classId": request.classId.strip(), "initialCredits": request.initialCredits}

    @router.post("/{organization_id}/students/batch")
    def batch_provision(
        organization_id: str,
        request: BatchProvisionRequest,
        session: SessionContext = Depends(staff_dependency),
    ) -> dict[str, object]:
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        if session.role == "teacher":
            access.require_classroom(session, request.classId)
        expires_at = normalize_account_expiry(request.expiresAt)
        students = auth_service.provision_students(
            prefix=request.prefix,
            count=request.count,
            class_id=request.classId,
            initial_password=request.initialPassword,
            organization_id=organization_id,
            expires_at=expires_at,
        )
        if usage is not None:
            for student in students:
                usage.set_limit("student", student.username, "credits", request.initialCredits)
                # The allowance itself stays an overwrite; the ledger only needs the
                # one-off audit line so "granted" always reconciles with the entries.
                usage.record_initial_grant("student", student.username, "credits", request.initialCredits, actor_id=session.user_id)
        if audit_log:
            audit_log.record(organization_id=organization_id, actor_id=session.user_id, action="students.provisioned", target_type="classroom", target_id=request.classId)
        # 记录这一批：请求数、实际写入数、班级、操作者、初始积分与有效期。
        # 少了这一条，页面刷新后「昨天开了几个、为什么少了两个」就再也查不到。
        batch = None
        if provision_batches is not None:
            batch = provision_batches.record(
                organization_id=organization_id,
                operator_id=session.user_id,
                prefix=request.prefix,
                class_id=request.classId,
                requested=request.count,
                usernames=[student.username for student in students],
                initial_credits=request.initialCredits,
                expires_at=expires_at.isoformat() if expires_at else None,
            )
        return {
            "students": [
                {
                    "username": student.username,
                    "classId": student.class_id,
                    "initialPassword": student.initial_password,
                    "initialCredits": request.initialCredits,
                }
                for student in students
            ],
            "batch": batch,
        }

    @router.get("/{organization_id}/provision-batches")
    def list_provision_batches(organization_id: str, limit: int = Query(default=20, ge=1, le=100), session: SessionContext = Depends(account_admin_dependency)) -> dict[str, object]:
        """账号分发记录：按时间倒序，带每批实际写入的账号名。"""
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        if provision_batches is None:
            return {"batches": []}
        return {"batches": provision_batches.list_for_organization(organization_id, limit)}

    @router.get("/{organization_id}/students")
    def list_students(
        organization_id: str,
        search: str | None = Query(default=None, max_length=80),
        class_id: str | None = Query(default=None, alias="classId", max_length=80),
        enabled: bool | None = Query(default=None),
        expired: bool | None = Query(default=None),
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=500),
        session: SessionContext = Depends(staff_dependency),
    ) -> dict[str, object]:
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        allowed_classes = access.teacher_class_ids(session) if session.role == "teacher" else None
        if allowed_classes is not None and class_id is not None and class_id not in allowed_classes:
            raise HTTPException(status_code=403, detail="teacher is not assigned to this classroom")
        students = auth_service.users_for_organization(
            organization_id,
            role="student",
            search=search,
            class_id=class_id,
            enabled=enabled,
            expired=expired,
            offset=0 if allowed_classes is not None else offset,
            limit=None if allowed_classes is not None else limit,
        )
        if allowed_classes is not None:
            students = [(username, student) for username, student in students if student.class_id in allowed_classes][offset:offset + limit]
        return {
            "students": [
                {
                    "username": username,
                    "userId": student.user_id,
                    "organizationId": student.organization_id,
                    "classId": student.class_id,
                    "enabled": student.enabled,
                    "expired": student.expires_at is not None and student.expires_at <= datetime.now(timezone.utc),
                    "expiresAt": student.expires_at.isoformat() if student.expires_at else None,
                    "creditBalance": next((max(0, int(item["limit"]) - int(item["used"]) - int(item["reserved"])) for item in usage.summary("student", student.user_id) if item["metric"] == "credits"), None) if usage else None,
                }
                for username, student in students
            ],
            "offset": offset,
            "limit": limit,
        }

    @router.post("/{organization_id}/students/{username}/reset-password")
    def reset_student_password(organization_id: str, username: str, request: ResetPasswordRequest, session: SessionContext = Depends(account_admin_dependency)) -> dict[str, str]:
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        if len(request.password) < 8:
            raise HTTPException(status_code=422, detail="password must be at least 8 characters")
        require_student_username(organization_id, username)
        try:
            auth_service.reset_password(username, organization_id, request.password)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="student not found") from exc
        if audit_log:
            audit_log.record(organization_id=organization_id, actor_id=session.user_id, action="student.password_reset", target_type="student", target_id=username)
        return {"username": username, "status": "password_reset"}

    @router.post("/{organization_id}/students/{username}/state")
    def set_student_state(organization_id: str, username: str, request: AccountStateRequest, session: SessionContext = Depends(account_admin_dependency)) -> dict[str, object]:
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        require_student_username(organization_id, username)
        try:
            auth_service.set_enabled(username, organization_id, request.enabled)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="student not found") from exc
        if audit_log:
            audit_log.record(organization_id=organization_id, actor_id=session.user_id, action="student.enabled_changed", target_type="student", target_id=username)
        return {"username": username, "enabled": request.enabled}

    @router.post("/{organization_id}/students/{username}/expiry")
    def set_student_expiry(organization_id: str, username: str, request: AccountExpiryRequest, session: SessionContext = Depends(account_admin_dependency)) -> dict[str, object]:
        if session.role != "platform_admin" and session.organization_id != organization_id:
            raise HTTPException(status_code=403, detail="organization access denied")
        require_student_username(organization_id, username)
        expires_at = normalize_account_expiry(request.expiresAt)
        try:
            auth_service.set_expiry(username, organization_id, expires_at)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="student not found") from exc
        if audit_log:
            audit_log.record(organization_id=organization_id, actor_id=session.user_id, action="student.expiry_changed", target_type="student", target_id=username)
        return {"username": username, "expiresAt": expires_at.isoformat() if expires_at else None}

    return router
