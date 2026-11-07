import os
import uuid
import zipfile
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from apps.api.app.auth.dependencies import require_role, require_session
from apps.api.app.auth.access import TeachingAccess
from apps.api.app.auth.service import AuthService, SessionContext
from apps.api.app.audit.service import AuditLog
from apps.api.app.settings.dependencies import require_student_creative_access
from apps.api.app.settings.service import SettingsStore
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.core.scanning import UnsafeUploadError, build_upload_scanner, scan_upload
from .catalog import CreativeAsset, CreativeAssetCatalog, is_published
from .state_machine import AssetStateMachine, IllegalTransition
from .artifact_storage import WorkArtifactStore
from .interactions import WorkInteractionStore
from .deployments import DeploymentService, ZipProjectAnalyzer, deployment_payload
from .showcase_media import ShowcaseMediaStore
from .html_service import HtmlWorkspaceService
from apps.api.app.sharing.links import ShareLinkService, share_url_for


# 单件详情里允许内联返回的 content 上限。真实库有 58 MB 的单文件 HTML 案例，
# 整包塞进 JSON 会让展示墙/详情页直接卡死；超过上限改走 /works/{id}/content 按需取。
CONTENT_INLINE_LIMIT = 512 * 1024


class CreateAssetRequest(BaseModel):
    projectId: str
    kind: str = Field(pattern="^(text|image|music|video|webpage|lesson|report)$")
    title: str = Field(min_length=1, max_length=120)
    previewUrl: str = ""
    prompt: str = ""
    content: str = Field(default="", max_length=100000)


class ReviewAssetRequest(BaseModel):
    # 审核入口只允许「通过 / 驳回」两值；移除单条入口的 ``pending`` 能力（设计 N2/I4）。
    state: str = Field(pattern="^(approved|rejected)$")
    featured: bool = False
    # 被审核通过的那一版 ``HtmlVersion.version_id``；留空则沿用 asset 既有值（S4 版本审核）。
    reviewedVersionId: str = ""
    # 审核意见（驳回时建议必填）。
    reviewNote: str = ""


class UpdateAssetMetadataRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    previewUrl: str | None = Field(default=None, max_length=2000)
    coverUrl: str | None = Field(default=None, max_length=2000)
    processSteps: list[str] | None = Field(default=None, max_length=8)
    gradeMin: int | None = Field(default=None, ge=3, le=6)
    gradeMax: int | None = Field(default=None, ge=3, le=6)
    visibility: str | None = Field(default=None, pattern="^(organization|private)$")
    isExample: bool | None = None


class PublishDeploymentRequest(BaseModel):
    previewUrl: str = Field(min_length=8, max_length=2000)


class BatchReviewRequest(BaseModel):
    assetIds: list[str] = Field(min_length=1, max_length=500)
    state: str = Field(pattern="^(approved|rejected)$")
    featured: bool = False


class InteractionRequest(BaseModel):
    body: str = Field(default="", max_length=2000)


class LikeRequest(BaseModel):
    enabled: bool = True


class DeleteWorkRequest(BaseModel):
    """Optional body of ``DELETE /works/{asset_id}`` (trash instead of erase)."""

    reason: str = Field(default="", max_length=200)


# How long a trashed work stays recoverable before it may be purged.
TRASH_RETENTION_DAYS = 30


def attachment_disposition(filename: str, disposition: str = "attachment") -> str:
    """Builds a Content-Disposition value that survives non-ASCII names.

    Starlette encodes response headers as latin-1, so a Chinese file name raises
    UnicodeEncodeError and turns the download into a 500. The ASCII fallback
    keeps simple clients working while ``filename*`` (RFC 5987) carries the
    real name.
    """

    fallback = "".join(character if character.isascii() and (character.isalnum() or character in "-_. ") else "_" for character in filename).strip() or "download"
    return f"{disposition}; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


def create_asset_router(auth_service: AuthService, catalog: CreativeAssetCatalog, settings_store: SettingsStore | None = None, audit_log: AuditLog | None = None, classrooms: AssistanceManager | None = None, artifact_store: WorkArtifactStore | None = None, interactions: WorkInteractionStore | None = None, deployments: DeploymentService | None = None, showcase_media: ShowcaseMediaStore | None = None, html_service: HtmlWorkspaceService | None = None, shares: ShareLinkService | None = None) -> APIRouter:
    router = APIRouter(prefix="/works", tags=["works"])
    session_dependency = require_session(auth_service)
    student_dependency = require_role(session_dependency, "student")
    creative_dependency = require_student_creative_access(student_dependency, settings_store, auth_service, classrooms) if settings_store else student_dependency
    uploads = artifact_store or WorkArtifactStore(os.getenv("WORK_ARTIFACT_STORAGE_PATH", "var/work-artifacts"))
    interaction_store = interactions or WorkInteractionStore(os.getenv("WORK_INTERACTION_STORAGE_PATH", "var/work-interactions"))
    deployment_service = deployments or DeploymentService(os.getenv("DEPLOYMENT_STORAGE_PATH", "var/deployments"))
    showcase_media_store = showcase_media or ShowcaseMediaStore(os.getenv("SHOWCASE_MEDIA_STORAGE_PATH", "var/showcase-media"))
    analyzer = ZipProjectAnalyzer()
    upload_scanner = build_upload_scanner()
    access = TeachingAccess(auth_service, classrooms)
    machine = AssetStateMachine(catalog)

    def can_manage_work(asset: CreativeAsset, session: SessionContext) -> bool:
        return session.role in {"organization_admin", "platform_admin"} or asset.owner_user_id == session.user_id or access.can_manage_student(session, asset.owner_user_id)

    def checked_work(asset_id: str, session: SessionContext, *, manage: bool = False) -> CreativeAsset:
        asset = catalog.get(asset_id, session.organization_id)
        if can_manage_work(asset, session):
            return asset
        # 三态分离（R01）：非管理者只能访问「已发布」作品（已提交 + 审核通过 + 机构可见）。
        # 草稿（work_state=draft）即使带着 approved 这类非法组合也不对外可见，从源头堵住外泄。
        if not manage and is_published(asset):
            return asset
        raise HTTPException(status_code=403, detail="work access denied")

    @router.post("")
    def create_asset(request: CreateAssetRequest, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        if session.role == "student":
            creative_dependency(session)
        return asset_payload(catalog.create(project_id=request.projectId, organization_id=session.organization_id, owner_user_id=session.user_id, kind=request.kind, title=request.title, preview_url=request.previewUrl, prompt=request.prompt, content=request.content, origin="student", origin_ref=""))

    @router.post("/upload")
    async def upload_external_work(
        file: UploadFile = File(...),
        title: str = Form(""),
        ownerUserId: str = Form(""),
        publishAsExample: bool = Form(False),
        session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin")),
    ) -> dict[str, object]:
        filename = file.filename or "uploaded-work"
        extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if extension not in {"html", "htm", "zip"}:
            raise HTTPException(status_code=422, detail="only .html and .zip project packages are supported")
        content = await file.read()
        limit = int(os.getenv("WORK_ARTIFACT_MAX_BYTES", str(50 * 1024 * 1024)))
        if not content or len(content) > limit:
            raise HTTPException(status_code=422, detail="uploaded project is empty or exceeds the size limit")
        try:
            scan_upload(upload_scanner, content)
        except UnsafeUploadError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        is_static_html = extension in {"html", "htm"}
        owner_user_id = session.user_id
        if ownerUserId.strip():
            owner = auth_service.user_for_id(ownerUserId.strip())
            if owner is None or owner.organization_id != session.organization_id or owner.role != "student":
                raise HTTPException(status_code=422, detail="target student must be an active student in the current organization")
            access.require_student(session, owner.user_id)
            owner_user_id = owner.user_id
        work = catalog.create(
            # 每批上传单独一个 project_id：原先共用 f"upload-{owner_user_id}"，
            # 同一个老师的所有上传会挤在同一个 project 里，无法按批次追溯。
            # 保留 ``upload-`` 前缀，让既有的前缀判断与回填启发式仍然有效。
            project_id=f"upload-{uuid.uuid4().hex[:12]}", organization_id=session.organization_id, owner_user_id=owner_user_id,
            kind="webpage", title=(title.strip() or filename)[:120], preview_url="", prompt="教师上传作品" if is_static_html else "教师上传网站工程包（含数据库项目需部署后配置预览地址）",
            # origin 明确写成 teacher_upload：这不是学生自己创作的，展示墙不能标成「同学作品」。
            origin="teacher_upload", origin_ref=filename,
        )
        # D4：平台作品（不归属具体学生）导入后由服务端在一次处理内完成
        # create→submit→approve，不再依赖前端二次 review 调用，从源头消除
        # 「上传成功但审核请求失败」遗留的 pending 孤儿（设计 3.5 B1）。
        if publishAsExample and not ownerUserId.strip():
            submitted = machine.submit(work, actor_id=session.user_id)
            work = machine.approve(submitted, reviewed_version_id=work.version_id, featured=True, actor_id=session.user_id)
        artifact = uploads.save(work.asset_id, session.organization_id, filename, file.content_type or ("text/html" if is_static_html else "application/zip"), content)
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.uploaded", target_type="creative_asset", target_id=work.asset_id)
        deployment_record = None
        if not is_static_html:
            try:
                manifest = analyzer.analyze(content)
                env_template = {key: "" for key in (manifest.get("envTemplate") or {})}
                deployment_record = deployment_service.create(work.asset_id, session.organization_id, manifest, env_template)
                if audit_log:
                    audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.deployment_prepared", target_type="deployment", target_id=deployment_record.deployment_id)
            except (zipfile.BadZipFile, OSError, ValueError):
                deployment_record = None
        response = {**asset_payload(work), "artifact": artifact_payload(artifact), "uploadMode": "static_html" if is_static_html else "deployment_package"}
        if deployment_record:
            response["deployment"] = deployment_payload(deployment_record)
        else:
            response["deployment"] = None
        return response

    @router.get("/mine")
    def list_my_assets(session: SessionContext = Depends(require_role(session_dependency, "student"))) -> dict[str, object]:
        return {"works": [asset_payload(asset, include_content=False) for asset in catalog.list_for_owner(session.user_id, session.organization_id)]}

    @router.get("/review")
    def list_review_assets(
        kind: str | None = Query(default=None),
        review_state: str | None = Query(default=None, alias="reviewState"),
        featured: bool | None = Query(default=None),
        search: str | None = Query(default=None, max_length=80),
        origin: str | None = Query(default=None, description="来源筛选：student / teacher_upload / platform，不传表示全部"),
        session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin")),
    ) -> dict[str, object]:
        return {"works": [asset_payload(asset, include_content=False) for asset in catalog.list_for_review(session.organization_id, kind=kind, review_state=review_state, featured=featured, search=search, origin=origin) if can_manage_work(asset, session)]}

    @router.get("/showcase")
    def list_showcase(
        kind: str | None = Query(default=None),
        limit: int = Query(default=24, ge=1, le=100),
        sort: str = Query(default="featured", pattern="^(featured|newest|popular)$"),
        origin: str | None = Query(default=None, description="来源筛选：student / teacher_upload / platform，不传表示全部"),
        session: SessionContext = Depends(session_dependency),
    ) -> dict[str, object]:
        works = [asset for asset in catalog.list_showcase(session.organization_id, kind=kind, limit=100, sort=sort, origin=origin) if asset.visibility == "organization" or asset.owner_user_id == session.user_id]
        if sort == "popular":
            works.sort(key=lambda asset: (interaction_store.favorite_count(asset.asset_id), interaction_store.like_count(asset.asset_id), asset.featured, asset.asset_id), reverse=True)
        return {"works": [showcase_payload(asset, interaction_store, session.user_id) for asset in works[:limit]]}

    # NOTE: ``/works/trash`` must be registered before ``/works/{asset_id}`` —
    # FastAPI matches routes in registration order, otherwise "trash" would be
    # swallowed as an asset id.
    @router.get("/trash")
    def list_trashed_assets(session: SessionContext = Depends(require_role(session_dependency, "organization_admin", "platform_admin"))) -> dict[str, object]:
        return {
            "works": [trash_payload(asset) for asset in catalog.list_deleted(session.organization_id, limit=200)],
            "retentionDays": TRASH_RETENTION_DAYS,
        }

    @router.post("/{asset_id}/review")
    def review_asset(asset_id: str, request: ReviewAssetRequest, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        try:
            asset = checked_work(asset_id, session, manage=True)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        try:
            if request.state == "approved":
                asset = machine.approve(asset, reviewed_version_id=request.reviewedVersionId, review_note=request.reviewNote, featured=request.featured, actor_id=session.user_id)
            else:
                asset = machine.reject(asset, review_note=request.reviewNote, featured=request.featured, actor_id=session.user_id)
        except IllegalTransition as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.reviewed", target_type="creative_asset", target_id=asset_id)
        return asset_payload(asset)

    @router.post("/{asset_id}/submit")
    def submit_work(asset_id: str, session: SessionContext = Depends(require_role(session_dependency, "student", "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        """M2：draft → submitted。学生提交审核，或教师代交。"""
        try:
            asset = catalog.get(asset_id, session.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        if not can_manage_work(asset, session):
            raise HTTPException(status_code=403, detail="work access denied")
        try:
            submitted = machine.submit(asset, actor_id=session.user_id)
        except IllegalTransition as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.submitted", target_type="creative_asset", target_id=asset_id)
        return asset_payload(submitted)

    @router.post("/{asset_id}/withdraw")
    def withdraw_work(asset_id: str, session: SessionContext = Depends(require_role(session_dependency, "student", "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        """M3：submitted/pending → draft。仅当审核态仍为 pending 才允许（已出结果不可无声打回）。"""
        try:
            asset = catalog.get(asset_id, session.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        if not can_manage_work(asset, session):
            raise HTTPException(status_code=403, detail="work access denied")
        try:
            withdrawn = machine.withdraw(asset)
        except IllegalTransition as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.withdrawn", target_type="creative_asset", target_id=asset_id)
        return asset_payload(withdrawn)

    @router.put("/{asset_id}/metadata")
    def update_asset_metadata(asset_id: str, request: UpdateAssetMetadataRequest, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        steps = None
        if request.processSteps is not None:
            steps = tuple(step.strip() for step in request.processSteps if step.strip())
            if len(steps) != len(request.processSteps):
                raise HTTPException(status_code=422, detail="process steps cannot be blank")
        try:
            current = checked_work(asset_id, session, manage=True)
            grade_min = request.gradeMin if request.gradeMin is not None else current.grade_min
            grade_max = request.gradeMax if request.gradeMax is not None else current.grade_max
            if grade_min > grade_max:
                raise HTTPException(status_code=422, detail="minimum grade cannot exceed maximum grade")
            asset = catalog.update_metadata(
                asset_id,
                session.organization_id,
                title=request.title.strip() if request.title is not None else None,
                preview_url=request.previewUrl.strip() if request.previewUrl is not None else None,
                cover_url=request.coverUrl.strip() if request.coverUrl is not None else None,
                process_steps=steps,
                grade_min=grade_min,
                grade_max=grade_max,
                visibility=request.visibility,
                is_example=request.isExample,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.metadata_updated", target_type="creative_asset", target_id=asset_id)
        return asset_payload(asset)

    @router.post("/{asset_id}/media/{slot}")
    async def upload_showcase_media(asset_id: str, slot: str, file: UploadFile = File(...), session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        if slot not in {"cover", "preview"}:
            raise HTTPException(status_code=422, detail="media slot must be cover or preview")
        try:
            asset = checked_work(asset_id, session, manage=True)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        filename = file.filename or "showcase-media"
        extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        image_extensions = {"jpg", "jpeg", "png", "webp", "gif"}
        media_extensions = image_extensions | {"mp3", "wav", "m4a", "mp4", "webm"}
        allowed_extensions = image_extensions if slot == "cover" else media_extensions
        if extension not in allowed_extensions:
            raise HTTPException(status_code=422, detail="unsupported showcase media file type")
        if slot == "preview" and asset.kind == "image" and extension not in image_extensions:
            raise HTTPException(status_code=422, detail="image works require an image preview")
        if slot == "preview" and asset.kind == "music" and extension not in {"mp3", "wav", "m4a"}:
            raise HTTPException(status_code=422, detail="music works require an audio preview")
        if slot == "preview" and asset.kind == "video" and extension not in {"mp4", "webm"}:
            raise HTTPException(status_code=422, detail="video works require a video preview")
        content = await file.read()
        limit = int(os.getenv("SHOWCASE_MEDIA_MAX_BYTES", str(50 * 1024 * 1024)))
        if not content or len(content) > limit:
            raise HTTPException(status_code=422, detail="showcase media is empty or exceeds the size limit")
        try:
            scan_upload(upload_scanner, content)
        except UnsafeUploadError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        media = showcase_media_store.save(asset_id, session.organization_id, slot, filename, file.content_type or "application/octet-stream", content)
        media_url = f"/works/{asset_id}/media/{slot}"
        asset = catalog.update_metadata(asset_id, session.organization_id, cover_url=media_url if slot == "cover" else None, preview_url=media_url if slot == "preview" else None)
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.media_uploaded", target_type="creative_asset", target_id=asset_id)
        return {"work": asset_payload(asset), "media": {"slot": media.slot, "filename": media.filename, "contentType": media.content_type, "size": media.size, "url": media_url}}

    @router.get("/{asset_id}/media/{slot}")
    def get_showcase_media(asset_id: str, slot: str, session: SessionContext = Depends(session_dependency)) -> Response:
        try:
            asset = checked_work(asset_id, session)
            # 三态分离（R11/R15/R20）：非作者学生只能访问「已发布」作品。
            # 改用 is_published 复合判定，覆盖 work_state==submitted 这一维度，
            # 避免 draft+approved 非法组合的遗留数据被外泄（设计 3.6）。
            if session.role == "student" and asset.owner_user_id != session.user_id and not is_published(asset):
                raise HTTPException(status_code=403, detail="work access denied")
            media = showcase_media_store.get(asset_id, session.organization_id, slot)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="showcase media not found") from exc
        try:
            content = showcase_media_store.read(media)
        except FileNotFoundError as missing:
            # The record survived but the blob did not: that is a missing file,
            # not a server bug, so it must not surface as a 500.
            raise HTTPException(status_code=404, detail="展示媒体文件缺失") from missing
        return Response(content, media_type=media.content_type, headers={"Content-Disposition": attachment_disposition(media.filename, "inline")})

    @router.delete("/{asset_id}")
    def delete_asset(asset_id: str, payload: DeleteWorkRequest | None = None, session: SessionContext = Depends(require_role(session_dependency, "organization_admin", "platform_admin"))) -> dict[str, object]:
        """Moves a work into the 30-day trash instead of erasing it.

        The artifact, the showcase media, the deployment records, the
        interactions and the html versions are intentionally kept so
        ``POST /works/{id}/restore`` is lossless. Public share links are revoked
        right away, because the work itself is no longer reachable.
        """
        try:
            asset = catalog.soft_delete(asset_id, session.organization_id, actor_id=session.user_id, reason=payload.reason if payload else "")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        revoked = shares.revoke_all_for_asset(asset_id, session.organization_id) if shares is not None else 0
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.deleted", target_type="creative_asset", target_id=asset_id)
        return {"assetId": asset_id, "status": "deleted", "deletedAt": asset.deleted_at, "deletedBy": asset.deleted_by, "deletedReason": asset.deleted_reason, "revokedShares": revoked, "retentionDays": TRASH_RETENTION_DAYS}

    @router.post("/{asset_id}/restore")
    def restore_asset(asset_id: str, session: SessionContext = Depends(require_role(session_dependency, "organization_admin", "platform_admin"))) -> dict[str, object]:
        """Brings a trashed work back to its original listings."""
        try:
            asset = catalog.restore(asset_id, session.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.restored", target_type="creative_asset", target_id=asset_id)
        return asset_payload(asset)

    @router.delete("/{asset_id}/purge")
    def purge_asset(asset_id: str, session: SessionContext = Depends(require_role(session_dependency, "platform_admin"))) -> dict[str, object]:
        """Irreversibly deletes a work together with every related record.

        Platform admins only: this is the one operation a backup is needed for.
        """
        try:
            catalog.get(asset_id, session.organization_id, include_deleted=True)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        removed = {
            "artifacts": 0,
            "showcaseMedia": showcase_media_store.delete_for_asset(asset_id, session.organization_id),
            "deployments": deployment_service.delete_for_asset(asset_id, session.organization_id),
            "interactions": interaction_store.delete_for_asset(asset_id),
            "shares": shares.delete_for_asset(asset_id, session.organization_id) if shares is not None else 0,
        }
        try:
            uploads.delete(asset_id, session.organization_id)
            removed["artifacts"] = 1
        except KeyError:
            removed["artifacts"] = 0
        catalog.delete(asset_id, session.organization_id)
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.purged", target_type="creative_asset", target_id=asset_id)
        return {"assetId": asset_id, "status": "purged", "removed": removed}

    @router.get("/{asset_id}/content")
    def get_work_content(asset_id: str, session: SessionContext = Depends(session_dependency)) -> Response:
        """按需返回作品正文（大件单文件 HTML / 文字作品）。

        三态分离（R15/R20 同口径）：非作者学生只能取「已发布」作品，草稿与
        未审核内容不得通过这条新端点外泄。
        """
        try:
            asset = checked_work(asset_id, session)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        if session.role == "student" and asset.owner_user_id != session.user_id and not is_published(asset):
            raise HTTPException(status_code=403, detail="work access denied")
        if not asset.content:
            raise HTTPException(status_code=404, detail="work content not found")
        return Response(asset.content, media_type="text/plain; charset=utf-8", headers={"Cache-Control": "private, no-store"})

    @router.get("/{asset_id}/download")
    def download_uploaded_work(asset_id: str, session: SessionContext = Depends(session_dependency)) -> Response:
        try:
            asset = checked_work(asset_id, session)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        # 三态分离（R15）：非作者学生只能下载「已发布」作品。
        if session.role == "student" and asset.owner_user_id != session.user_id and not is_published(asset):
            raise HTTPException(status_code=403, detail="work access denied")
        try:
            artifact = uploads.get(asset_id, session.organization_id)
        except KeyError as exc:
            if asset.kind != "webpage" or html_service is None:
                raise HTTPException(status_code=404, detail="uploaded work not found") from exc
            try:
                project = html_service.get(asset.project_id, asset.owner_user_id)
            except (LookupError, PermissionError) as missing:
                raise HTTPException(status_code=404, detail="webpage file not found") from missing
            version = reviewed_version(asset, project)
            artifact = uploads.save(asset_id, session.organization_id, "my-webpage.html", "text/html", version.html.encode("utf-8"))
        try:
            content = uploads.read(artifact)
        except FileNotFoundError as missing:
            # Separate from the KeyError branch above: the fallback that rebuilds
            # a missing webpage artifact depends on that branch staying untouched.
            raise HTTPException(status_code=404, detail="作品文件缺失，无法下载") from missing
        return Response(content, media_type=artifact.content_type, headers={"Content-Disposition": attachment_disposition(artifact.filename)})

    @router.get("/{asset_id}/shares")
    def list_work_shares(asset_id: str, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        try:
            asset = catalog.get(asset_id, session.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        # Authors see their own links; staff who manage the author see them too.
        if not can_manage_work(asset, session):
            raise HTTPException(status_code=403, detail="work access denied")
        if shares is None:
            return {"shares": []}
        return {"shares": [
            {"token": link.token, "shareUrl": share_url_for(link.token), "createdAt": link.created_at, "expiresAt": link.expires_at.isoformat() if link.expires_at else None, "revoked": link.revoked}
            for link in shares.list_active_for_project(asset_id, session.organization_id)
        ]}

    @router.post("/review/batch")
    def batch_review(request: BatchReviewRequest, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        for asset_id in dict.fromkeys(request.assetIds):
            try:
                checked_work(asset_id, session, manage=True)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail="work not found") from exc
        reviewed = []
        for asset_id in dict.fromkeys(request.assetIds):
            try:
                asset = checked_work(asset_id, session, manage=True)
                if request.state == "approved":
                    asset = machine.approve(asset, reviewed_version_id="", review_note="", featured=request.featured, actor_id=session.user_id)
                else:
                    asset = machine.reject(asset, review_note="", featured=request.featured, actor_id=session.user_id)
                reviewed.append(asset_payload(asset, include_content=False))
            except KeyError:
                continue
            except IllegalTransition:
                # 非法的批量项（如已驳回直接通过 N3、已通过重复审 N2 变体）跳过，不阻断其余
                continue
        if audit_log:
            for asset in reviewed:
                audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.reviewed", target_type="creative_asset", target_id=asset["assetId"])
        return {"reviewed": len(reviewed), "works": reviewed}

    @router.post("/{asset_id}/like")
    def like_work(asset_id: str, request: LikeRequest, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        try:
            checked_work(asset_id, session)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        liked = interaction_store.toggle_like(asset_id, session.user_id, request.enabled)
        return {"assetId": asset_id, "liked": liked, "likeCount": interaction_store.like_count(asset_id)}

    @router.post("/{asset_id}/favorite")
    def favorite_work(asset_id: str, request: LikeRequest, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        try:
            checked_work(asset_id, session)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        favorited = interaction_store.toggle_favorite(asset_id, session.user_id, request.enabled)
        return {"assetId": asset_id, "favorited": favorited, "favoriteCount": interaction_store.favorite_count(asset_id)}

    @router.get("/{asset_id}/comments")
    def list_comments(asset_id: str, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        try:
            checked_work(asset_id, session)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        return {"comments": [comment_payload(comment) for comment in interaction_store.list_comments(asset_id, session.organization_id)], "likeCount": interaction_store.like_count(asset_id), "liked": interaction_store.liked_by(asset_id, session.user_id), "favoriteCount": interaction_store.favorite_count(asset_id), "favorited": interaction_store.favorited_by(asset_id, session.user_id)}

    @router.post("/{asset_id}/comments")
    def add_comment(asset_id: str, request: InteractionRequest, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        try:
            checked_work(asset_id, session, manage=True)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        if not request.body.strip():
            raise HTTPException(status_code=422, detail="comment body is required")
        comment = interaction_store.add_comment(asset_id, session.organization_id, session.user_id, session.role, request.body)
        return comment_payload(comment)

    @router.post("/{asset_id}/deployments/prepare")
    def prepare_deployment(asset_id: str, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        try:
            checked_work(asset_id, session, manage=True)
            artifact = uploads.get(asset_id, session.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="uploaded work not found") from exc
        if not artifact.content_type == "application/zip" and not artifact.filename.lower().endswith(".zip"):
            raise HTTPException(status_code=422, detail="deployment preparation only supports .zip project packages")
        content = uploads.read(artifact)
        try:
            manifest = analyzer.analyze(content)
        except (zipfile.BadZipFile, OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="invalid zip project package") from exc
        env_template = {key: "" for key in (manifest.get("envTemplate") or {})}
        record = deployment_service.create(asset_id, session.organization_id, manifest, env_template)
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.deployment_prepared", target_type="deployment", target_id=record.deployment_id)
        return deployment_payload(record)

    @router.get("/{asset_id}/deployments")
    def list_deployments(asset_id: str, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        try:
            checked_work(asset_id, session, manage=True)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        return {"deployments": [deployment_payload(record) for record in deployment_service.list_for_asset(asset_id, session.organization_id)]}

    @router.get("/{asset_id}/deployments/{deployment_id}")
    def get_deployment(asset_id: str, deployment_id: str, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        try:
            checked_work(asset_id, session, manage=True)
            record = deployment_service.get(deployment_id, session.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="deployment not found") from exc
        if record.asset_id != asset_id:
            raise HTTPException(status_code=404, detail="deployment not found")
        return deployment_payload(record)

    @router.put("/{asset_id}/deployments/{deployment_id}/publish")
    def publish_deployment(asset_id: str, deployment_id: str, request: PublishDeploymentRequest, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        parsed = urlparse(request.previewUrl.strip())
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise HTTPException(status_code=422, detail="published preview URL must be a valid HTTPS URL")
        try:
            checked_work(asset_id, session, manage=True)
            record = deployment_service.get(deployment_id, session.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="deployment not found") from exc
        if record.asset_id != asset_id:
            raise HTTPException(status_code=404, detail="deployment not found")
        published = deployment_service.publish(deployment_id, session.organization_id, request.previewUrl.strip())
        asset = catalog.update_metadata(asset_id, session.organization_id, preview_url=published.published_url)
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.deployment_published", target_type="deployment", target_id=deployment_id)
        return {"deployment": deployment_payload(published), "work": asset_payload(asset)}

    @router.get("/{asset_id}")
    def get_asset(asset_id: str, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        try:
            asset = checked_work(asset_id, session)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        # 三态分离（R20）：非作者学生只能查看「已发布」作品。
        if session.role == "student" and asset.owner_user_id != session.user_id and not is_published(asset):
            raise HTTPException(status_code=403, detail="work access denied")
        return asset_payload(asset)

    return router


def reviewed_version(asset: CreativeAsset, project):
    """Returns the project version this work should be served from.

    三态分离 / 版本审核（S4）：优先指向「被审核通过的版本」(``reviewed_version_id``)，
    其次退回创作时关联的 ``version_id``；二者都缺失再按标题兜底（兼容无版本实体存量）。
    这样审核通过后，即使学生继续生成新版本（草稿），对外下载/预览仍锁定在已审版本（I7/I8）。
    """
    target_id = asset.reviewed_version_id or asset.version_id
    if target_id:
        matched = next((version for version in project.versions if version.version_id == target_id), None)
        if matched is None:
            raise HTTPException(status_code=404, detail="作品文件缺失且版本已不存在")
        return matched
    fallback = next((version for version in reversed(project.versions) if version.title == asset.title), None)
    if fallback is None:
        raise HTTPException(status_code=404, detail="webpage file not found")
    return fallback


def asset_payload(asset: CreativeAsset, *, include_content: bool = True) -> dict[str, object]:
    """单件作品载荷。

    列表端点一律传 ``include_content=False``：真实库 43 件可见作品的 content 合计
    114 MB，内联返回会让展示墙首次加载直接卡死。超过 ``CONTENT_INLINE_LIMIT`` 的
    大件即使单件详情也不内联，改为给 ``contentUrl`` 由前端按需取，避免 58 MB JSON。
    ``contentAvailable`` 让前端能区分「没有内容」与「内容需要另取」。
    """
    has_content = bool(asset.content)
    inline = include_content and has_content and len(asset.content) <= CONTENT_INLINE_LIMIT
    return {
        "assetId": asset.asset_id, "projectId": asset.project_id, "ownerUserId": asset.owner_user_id,
        "kind": asset.kind, "title": asset.title, "previewUrl": asset.preview_url, "prompt": asset.prompt,
        "reviewState": asset.review_state, "workState": asset.work_state, "featured": asset.featured, "coverUrl": asset.cover_url,
        "processSteps": list(asset.process_steps), "gradeMin": asset.grade_min, "gradeMax": asset.grade_max,
        "visibility": asset.visibility, "isExample": asset.is_example,
        "lyrics": asset.lyrics, "durationSeconds": asset.duration_seconds,
        "content": asset.content if inline else "",
        "contentAvailable": has_content,
        "contentUrl": f"/works/{asset.asset_id}/content" if has_content and not inline else "",
        "versionId": asset.version_id, "reviewedVersionId": asset.reviewed_version_id,
        "deletedAt": asset.deleted_at, "deletedBy": asset.deleted_by, "deletedReason": asset.deleted_reason,
        # 来源出处，与「是否作为示例展示」的 isExample 是两个独立维度。
        "origin": asset.origin, "originRef": asset.origin_ref,
    }


def trash_payload(asset: CreativeAsset) -> dict[str, object]:
    """One trash row: the full work plus the retention deadline."""
    return {**asset_payload(asset, include_content=False), "retentionDays": TRASH_RETENTION_DAYS}


def showcase_payload(asset: CreativeAsset, interactions: WorkInteractionStore, user_id: str) -> dict[str, object]:
    return {
        **asset_payload(asset, include_content=False),
        "likeCount": interactions.like_count(asset.asset_id),
        "liked": interactions.liked_by(asset.asset_id, user_id),
        "favoriteCount": interactions.favorite_count(asset.asset_id),
        "favorited": interactions.favorited_by(asset.asset_id, user_id),
    }


def artifact_payload(artifact) -> dict[str, object]:
    return {"filename": artifact.filename, "contentType": artifact.content_type, "size": artifact.size}


def comment_payload(comment) -> dict[str, object]:
    return {"commentId": comment.comment_id, "authorUserId": comment.author_user_id, "authorRole": comment.author_role, "body": comment.body, "createdAt": comment.created_at}
