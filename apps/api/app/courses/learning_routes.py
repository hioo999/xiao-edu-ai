from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from apps.api.app.auth.dependencies import require_role, require_session
from apps.api.app.auth.access import TeachingAccess
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.auth.service import AuthService, SessionContext
from apps.api.app.audit.service import AuditLog
from apps.api.app.projects.catalog import CreativeAsset, CreativeAssetCatalog
from apps.api.app.projects.html_service import HtmlWorkspaceService
from apps.api.app.projects.versioning import current_version
from apps.api.app.reports.service import LearningEvent, ReportService
from .catalog import CourseCatalog
from .learning import HomeworkSubmission, LearningStore, progress_payload, submission_payload

ARCHIVED_SUBMISSION_MESSAGE = "课程已结课，不能再提交作业"


class ProgressRequest(BaseModel):
    percent: int = Field(ge=0, le=100)
    completed: bool = False
    lastBlockIndex: int = Field(ge=0)


class SubmissionRequest(BaseModel):
    content: str = Field(min_length=1, max_length=6000)
    assetId: str | None = Field(default=None, max_length=64)


class AnnotationRequest(BaseModel):
    # feedback 一旦漏传或写错字段名，旧行为是默认 "" 并且静默把老师批注清空。
    # 这里改成必填 + 拒绝未知字段，让写错的请求直接 422，不再产生「成功返回但批注没了」。
    model_config = ConfigDict(extra="forbid")
    feedback: str = Field(max_length=4000)
    status: str = Field(default="reviewed", pattern="^(reviewed|rejected)$")


def create_learning_router(auth_service: AuthService, courses: CourseCatalog, learning: LearningStore, audit_log: AuditLog | None = None, reports: ReportService | None = None, classrooms: AssistanceManager | None = None, creative_assets: CreativeAssetCatalog | None = None, html_service: HtmlWorkspaceService | None = None) -> APIRouter:
    router = APIRouter(prefix="/learning", tags=["learning"])
    session_dependency = require_session(auth_service)
    student_dependency = require_role(session_dependency, "student")
    teacher_dependency = require_role(session_dependency, "teacher", "organization_admin", "platform_admin")
    access = TeachingAccess(auth_service, classrooms)

    def published_course_for_student(student_id: str, organization_id: str, course_id: str):
        user = auth_service.user_for_id(student_id)
        if user is None or user.organization_id != organization_id or not user.class_id:
            raise HTTPException(status_code=404, detail="classroom not found")
        published = {course.course_id: course for course in courses.list_for_class(user.class_id, organization_id)}
        if course_id not in published:
            raise HTTPException(status_code=404, detail="course not published to your class")
        return published[course_id]

    def require_open_course(organization_id: str, course_id: str) -> None:
        """Reject homework for a finished course even though it left the classroom."""
        try:
            course = courses.get(course_id, organization_id)
        except (KeyError, PermissionError):
            return
        if course.archived:
            raise HTTPException(status_code=409, detail=ARCHIVED_SUBMISSION_MESSAGE)

    def checked_asset(asset_id: str, student_id: str, organization_id: str) -> CreativeAsset | None:
        """Only the submitting student's own work may be attached to homework."""
        if not asset_id:
            return None
        if creative_assets is None:
            raise HTTPException(status_code=422, detail="关联的作品不存在")
        try:
            asset = creative_assets.get(asset_id, organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=422, detail="关联的作品不存在") from exc
        if asset.owner_user_id != student_id:
            raise HTTPException(status_code=403, detail="只能关联自己的作品")
        return asset

    def live_asset_version(asset: CreativeAsset | None) -> str | None:
        """Current version of a web page, or ``None`` when it cannot be resolved.

        Only web pages carry real versions; every other kind is a single file and is
        reported as ``None`` (unknown) instead of "no version".
        """
        if asset is None or asset.kind != "webpage" or html_service is None:
            return None
        try:
            return current_version(html_service.get(asset.project_id, asset.owner_user_id)).version_id
        except (LookupError, PermissionError, StopIteration):
            return None

    def version_at_submission(asset: CreativeAsset | None) -> str:
        """Snapshot the version during submit; never fail the submission over it."""
        return live_asset_version(asset) or ""

    def current_versions_for(submissions: list[HomeworkSubmission]) -> dict[str, str | None]:
        """Map asset_id -> current web page version, one lookup per project.

        Keeps the teacher/student list endpoints free of an N+1 query per row. Only
        rows that actually recorded a version are resolved; the rest stay absent.
        """
        versions: dict[str, str | None] = {}
        project_versions: dict[str, str | None] = {}
        for submission in submissions:
            asset_id = submission.asset_id
            if not asset_id or not submission.asset_version or asset_id in versions:
                continue
            try:
                asset = creative_assets.get(asset_id, submission.organization_id) if creative_assets is not None else None
            except (KeyError, PermissionError):
                asset = None
            if asset is None:
                versions[asset_id] = None
                continue
            if asset.project_id not in project_versions:
                project_versions[asset.project_id] = live_asset_version(asset)
            versions[asset_id] = project_versions[asset.project_id]
        return versions

    @router.put("/progress/{course_id}")
    def upsert_progress(course_id: str, request: ProgressRequest, session: SessionContext = Depends(student_dependency)) -> dict[str, object]:
        course = published_course_for_student(session.user_id, session.organization_id, course_id)
        was_completed = False
        try:
            was_completed = learning.get_progress(session.user_id, course_id, session.organization_id).completed
        except KeyError:
            pass
        record = learning.upsert_progress(session.user_id, course_id, session.organization_id, request.percent, request.completed, request.lastBlockIndex)
        if reports and request.completed and not was_completed:
            reports.record(LearningEvent(session.user_id, "lesson.completed", course.title))
        return progress_payload(record)

    @router.get("/me/progress")
    def my_progress(session: SessionContext = Depends(student_dependency)) -> dict[str, list[dict[str, object]]]:
        return {"progress": [progress_payload(record) for record in learning.list_progress_for_student(session.user_id, session.organization_id)]}

    @router.post("/courses/{course_id}/submissions")
    def submit_homework(course_id: str, request: SubmissionRequest, session: SessionContext = Depends(student_dependency)) -> dict[str, object]:
        require_open_course(session.organization_id, course_id)
        course = published_course_for_student(session.user_id, session.organization_id, course_id)
        asset = checked_asset((request.assetId or "").strip(), session.user_id, session.organization_id)
        asset_id = asset.asset_id if asset is not None else ""
        # 记下交作业这一刻的网页版本：学生之后继续改作品，老师看到的仍是这次交的版本。
        submission = learning.submit_homework(session.user_id, course_id, session.organization_id, request.content, asset_id, version_at_submission(asset))
        if reports:
            reports.record(LearningEvent(session.user_id, "homework.submitted", course.title))
        return submission_payload(submission)

    @router.get("/me/submissions")
    def my_submissions(session: SessionContext = Depends(student_dependency)) -> dict[str, list[dict[str, object]]]:
        submissions = learning.list_submissions_for_student(session.user_id, session.organization_id)
        versions = current_versions_for(submissions)
        return {"submissions": [submission_payload(submission, versions.get(submission.asset_id)) for submission in submissions]}

    @router.get("/courses/{course_id}/progress")
    def course_progress(course_id: str, session: SessionContext = Depends(teacher_dependency)) -> dict[str, list[dict[str, object]]]:
        try:
            courses.get(course_id, session.organization_id)
        except (KeyError, PermissionError) as exc:
            raise HTTPException(status_code=404, detail="course not found") from exc
        return {"progress": [progress_payload(record) for record in learning.list_progress_for_course(course_id, session.organization_id) if access.can_manage_student(session, record.student_id)]}

    @router.get("/courses/{course_id}/submissions")
    def course_submissions(course_id: str, session: SessionContext = Depends(teacher_dependency)) -> dict[str, list[dict[str, object]]]:
        try:
            courses.get(course_id, session.organization_id)
        except (KeyError, PermissionError) as exc:
            raise HTTPException(status_code=404, detail="course not found") from exc
        submissions = [submission for submission in learning.list_submissions_for_course(course_id, session.organization_id) if access.can_manage_student(session, submission.student_id)]
        versions = current_versions_for(submissions)
        return {"submissions": [submission_payload(submission, versions.get(submission.asset_id)) for submission in submissions]}

    @router.post("/submissions/{submission_id}/annotate")
    def annotate_submission(submission_id: str, request: AnnotationRequest, session: SessionContext = Depends(teacher_dependency)) -> dict[str, object]:
        try:
            current = learning.get_submission(submission_id, session.organization_id)
            access.require_student(session, current.student_id)
            submission = learning.annotate(submission_id, session.organization_id, request.feedback, request.status)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="homework submission not found") from exc
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="homework.annotated", target_type="homework_submission", target_id=submission_id)
        if reports:
            reports.record(LearningEvent(submission.student_id, "homework.reviewed", submission.course_id))
        # 教师批注后前端会用这个返回体替换列表里的那条，标记必须一起带上，否则提示会一闪而过。
        return submission_payload(submission, current_versions_for([submission]).get(submission.asset_id))

    return router
