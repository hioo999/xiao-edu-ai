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
from apps.api.app.media.gateway import MediaProviderGateway
from apps.api.app.models.calls import ModelCallLog
from apps.api.app.models.gateway import ModelGateway
from apps.api.app.models.registry import ProviderRegistry
from .catalog import CreativeAsset, CreativeAssetCatalog, WORK_PURPOSES, WORK_SUBJECTS, is_published
from .state_machine import AssetStateMachine, IllegalTransition
from .artifact_storage import WorkArtifactStore
from .interactions import WorkInteractionStore
from .deployments import DeploymentService, ZipProjectAnalyzer, deployment_payload
from .showcase_media import ShowcaseMediaStore
from .html_service import HtmlWorkspaceService
from .documents import extract_outline, validate_document_upload
from .enrichment.jobs import JOB_STATES, EnrichmentJobStore
from .enrichment.service import (
    DailyLimitError,
    EnrichmentRejected,
    EnrichmentService,
    NoModelError,
)
from .title_normalizer import looks_like_filename, normalize_title
from . import public_works
from .public_works import PublicWorkStore
from apps.api.app.sharing.links import ShareLinkService, share_url_for


# 单件详情里允许内联返回的 content 上限。真实库有 58 MB 的单文件 HTML 案例，
# 整包塞进 JSON 会让展示墙/详情页直接卡死；超过上限改走 /works/{id}/content 按需取。
CONTENT_INLINE_LIMIT = 512 * 1024

#: 允许 ``POST /works/upload`` 上传的扩展名。``doc`` / ``ppt``（97-2003 老格式）
#: 无法安全解析，明确 422 并提示另存为新格式。
UPLOAD_EXTENSIONS = frozenset({"html", "htm", "zip", "pdf", "docx", "pptx"})
DOCUMENT_EXTENSIONS = frozenset({"pdf", "docx", "pptx"})
LEGACY_DOCUMENT_EXTENSIONS = frozenset({"doc", "ppt"})

#: 文档作品的下载 / 内联预览 media type。
DOCUMENT_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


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
    # 简介：老师手改后自动置 summary_source='manual' + summary_locked=true，
    # 否则下一次自动生成会把老师刚写的字覆盖掉。
    summary: str | None = Field(default=None, max_length=600)
    coverLocked: bool | None = None
    summaryLocked: bool | None = None
    # 作品分类：学科 + 用途，受控枚举，None 表示不动，空串表示清空。
    subject: str | None = Field(default=None, max_length=20)
    purpose: str | None = Field(default=None, max_length=20)


class EnrichmentRequest(BaseModel):
    """``POST /works/{asset_id}/enrichment/{cover,summary}`` 的 body。"""

    regenerate: bool = False
    prompt: str = Field(default="", max_length=800)
    force: bool = False


class EnrichmentBatchScope(BaseModel):
    kind: str | None = None
    origin: str | None = None
    workState: str | None = None
    missingOnly: bool = True


class EnrichmentBatchRequest(BaseModel):
    mode: str = Field(pattern="^(cover|summary|both|title)$")
    assetIds: list[str] | None = Field(default=None, max_length=100)
    scope: EnrichmentBatchScope | None = None
    limit: int = Field(default=50, ge=1, le=100)
    dryRun: bool = False


class TitleNormalizeRequest(BaseModel):
    apply: bool = False


class PublishDeploymentRequest(BaseModel):
    previewUrl: str = Field(min_length=8, max_length=2000)


class BatchReviewRequest(BaseModel):
    assetIds: list[str] = Field(min_length=1, max_length=500)
    state: str = Field(pattern="^(approved|rejected)$")
    featured: bool = False
    # 批量驳回写同一句理由：一件件填理由在几十件积压时不现实，但完全不写等于没审。
    reviewNote: str = Field(default="", max_length=400)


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


def create_asset_router(auth_service: AuthService, catalog: CreativeAssetCatalog, settings_store: SettingsStore | None = None, audit_log: AuditLog | None = None, classrooms: AssistanceManager | None = None, artifact_store: WorkArtifactStore | None = None, interactions: WorkInteractionStore | None = None, deployments: DeploymentService | None = None, showcase_media: ShowcaseMediaStore | None = None, html_service: HtmlWorkspaceService | None = None, shares: ShareLinkService | None = None, providers: ProviderRegistry | None = None, model_gateway: ModelGateway | None = None, media_gateway: MediaProviderGateway | None = None, model_call_log: ModelCallLog | None = None, enrichment_jobs: EnrichmentJobStore | None = None, public_work_store: PublicWorkStore | None = None) -> APIRouter:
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
    enrichment_job_store = enrichment_jobs or EnrichmentJobStore(os.getenv("PLATFORM_DB_PATH", "var/platform.db"))
    enrichment = EnrichmentService(
        catalog,
        enrichment_job_store,
        providers=providers,
        model_gateway=model_gateway,
        media_gateway=media_gateway,
        call_log=model_call_log,
        audit_log=audit_log,
        uploads=uploads,
        showcase_media=showcase_media_store,
    )

    public_store = public_work_store or PublicWorkStore(os.getenv("PUBLIC_WORK_STORAGE_PATH", "var/public-works"))

    def _register_upload(
        *,
        filename: str,
        extension: str,
        content: bytes,
        content_type: str,
        title: str,
        owner_user_id_raw: str,
        publish_as_example: bool,
        submit_for_review: bool,
        session: SessionContext,
        unpack_folder: bool = False,
    ) -> dict[str, object]:
        """上传入库的公共下半段：建作品 → 状态迁移 → 存档 → 解析 → 排队富化 → 回载荷。

        单文件上传与文件夹上传只在前半段不同（怎么拿到字节、怎么校验），
        从这里开始必须走同一条路 —— 两份实现迟早会在某次改动后分叉。
        """
        is_document = extension in DOCUMENT_EXTENSIONS
        is_static_html = extension in {"html", "htm"}
        # kind 按扩展名推断：课件是 document，网页与工程包仍是 webpage。
        work_kind = "document" if is_document else "webpage"
        owner_user_id = session.user_id
        if owner_user_id_raw.strip():
            owner = auth_service.user_for_id(owner_user_id_raw.strip())
            if owner is None or owner.organization_id != session.organization_id or owner.role != "student":
                raise HTTPException(status_code=422, detail="target student must be an active student in the current organization")
            access.require_student(session, owner.user_id)
            owner_user_id = owner.user_id
        # 老师没填标题时从文件名提纯，避免展厅里出现 ``03_水的循环-最终版.pptx``。
        manual_title = title.strip()
        cleaned_title, cleaned_source = normalize_title(filename)
        resolved_title = (manual_title or cleaned_title)[:120]
        title_source = "manual" if manual_title else cleaned_source
        work = catalog.create(
            # 每批上传单独一个 project_id：原先共用 f"upload-{owner_user_id}"，
            # 同一个老师的所有上传会挤在同一个 project 里，无法按批次追溯。
            # 保留 ``upload-`` 前缀，让既有的前缀判断与回填启发式仍然有效。
            project_id=f"upload-{uuid.uuid4().hex[:12]}", organization_id=session.organization_id, owner_user_id=owner_user_id,
            # ``prompt`` 不再硬编码「教师上传作品」：这句话会直接印在详情页上，
            # 被家长当成孩子自己的创作原话。教师上传的真实说明由老师自己填。
            kind=work_kind, title=resolved_title, preview_url="", prompt="",
            title_source=title_source,
            # origin 明确写成 teacher_upload：这不是学生自己创作的，展示墙不能标成「同学作品」。
            origin="teacher_upload", origin_ref=filename,
        )
        # D4：平台作品（不归属具体学生）导入后由服务端在一次处理内完成
        # create→submit→approve，不再依赖前端二次 review 调用，从源头消除
        # 「上传成功但审核请求失败」遗留的 pending 孤儿（设计 3.5 B1）。
        if publish_as_example and not owner_user_id_raw.strip():
            submitted = machine.submit(work, actor_id=session.user_id)
            work = machine.approve(submitted, reviewed_version_id=work.version_id, featured=True, actor_id=session.user_id)
        elif submit_for_review:
            # 只送审不上架：作品进「作品库 - 待处理」，由管理员决定发布还是下架。
            # 归到学生名下的上传同样送审（教师代交），学生端才看得到自己的作品进度。
            work = machine.submit(work, actor_id=session.user_id)
        default_type = DOCUMENT_MEDIA_TYPES.get(extension, "text/html" if is_static_html else "application/zip")
        artifact = uploads.save(work.asset_id, session.organization_id, filename, content_type or default_type, content)
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.document_uploaded" if is_document else "work.uploaded", target_type="creative_asset", target_id=work.asset_id)
        deployment_record = None
        upload_mode = "static_html" if is_static_html else ("document" if is_document else "deployment_package")
        # zip 先分清「纯静态站」还是「要跑服务端的工程」：工程包就算带着构建产物
        # index.html 也不该拿去做静态托管——它跑不起来，还会把源码目录摊到公开
        # 静态目录里（等于开源）。只有 projectType == static 才走解包预览。
        zip_manifest: dict[str, object] | None = None
        zip_is_static = False
        if extension == "zip":
            try:
                zip_manifest = analyzer.analyze(content)
                # 只排除要跑服务端的工程包；入口页叫 page.html / game.html 的
                # 静态站会被判成 unknown，这类照样该解包（解不出入口会自动降级）。
                zip_is_static = str(zip_manifest.get("projectType") or "") not in {"node", "python"}
            except (zipfile.BadZipFile, OSError, ValueError):
                zip_manifest = None
        # 解包挂预览。三条上传路径在这里汇合：
        #   - 文件夹上传：一定要解开，解不开就是坏包，直接 422；
        #   - 单个 zip（纯静态）：解出入口页就立即可看；解不出再按部署包处理；
        #   - 单个 html：包成单文件 zip 走同一条路。只有落进 public-works 才能进
        #     匿名展厅（``/gallery`` 的可见性要求 preview_url 或 content），
        #     否则「后台传上去了、展厅里找不到」永远说不清。
        if unpack_folder or extension == "zip":
            archive: bytes | None = content if (unpack_folder or zip_is_static) else None
        elif is_static_html:
            archive = public_works.build_archive([("index.html", content)])
        else:
            archive = None
        entry = ""
        if archive is not None:
            try:
                entry = public_store.unpack(work.asset_id, archive)
            except (ValueError, zipfile.BadZipFile, OSError) as exc:
                if unpack_folder:
                    raise HTTPException(status_code=422, detail=str(exc) or "作品文件夹解包失败") from exc
                # 单个 zip / html：解不开就降级，上传本身仍然成功。
                entry = ""
            else:
                if not entry and unpack_folder:
                    raise HTTPException(status_code=422, detail="文件夹里没有 index.html，无法确定从哪一页打开")
        if entry:
            work = catalog.update_metadata(work.asset_id, session.organization_id, preview_url=public_works.preview_url_for(work.asset_id, entry))
            if unpack_folder or extension == "zip":
                upload_mode = "folder"
            if audit_log:
                audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.folder_uploaded", target_type="creative_asset", target_id=work.asset_id)
        elif extension == "zip" and zip_manifest is not None:
            # 解不出静态入口页（工程包 / 无 html）：当部署包，准备部署清单。
            env_template = {key: "" for key in (zip_manifest.get("envTemplate") or {})}
            deployment_record = deployment_service.create(work.asset_id, session.organization_id, zip_manifest, env_template)
            if audit_log:
                audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.deployment_prepared", target_type="deployment", target_id=deployment_record.deployment_id)
        # 上传成功后自动排封面 + 简介；任何失败都不影响上传响应。
        enrichment.enqueue_quietly(work, "cover")
        enrichment.enqueue_quietly(work, "summary")
        # 入队会回写资产（无模型时写 cover_error），``work`` 是入队前的快照，
        # 直接用它会返回过期的 coverError。重新取一次再拼响应。
        try:
            work = catalog.get(work.asset_id, session.organization_id, include_deleted=True)
        except KeyError:  # pragma: no cover - 刚创建的作品不可能不存在
            pass
        response = {**asset_payload(work), "artifact": artifact_payload(artifact), "uploadMode": upload_mode}
        response["deployment"] = deployment_payload(deployment_record) if deployment_record else None
        return response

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

    def _document_payload(asset_id: str, session: SessionContext) -> tuple[CreativeAsset, object, bytes]:
        """取课件本体：只允许 document 类型，且沿用与下载一致的可见性判定。"""
        try:
            asset = checked_work(asset_id, session)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        if session.role == "student" and asset.owner_user_id != session.user_id and not is_published(asset):
            raise HTTPException(status_code=403, detail="work access denied")
        if asset.kind != "document":
            raise HTTPException(status_code=404, detail="work document not found")
        try:
            artifact = uploads.get(asset_id, session.organization_id)
            content = uploads.read(artifact)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work document not found") from exc
        except FileNotFoundError as missing:
            raise HTTPException(status_code=404, detail="作品文件缺失，无法打开") from missing
        return asset, artifact, content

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
        # 上传默认「入库即送审」（M2：draft → submitted）。此前后台只 create 出草稿，
        # 而 ``GET /works/review`` 只收 submitted，管理员传完刷新就看不到这件作品，
        # 默认路径等于断的。要留草稿的调用方显式传 false。
        submitForReview: bool = Form(True),
        session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin")),
    ) -> dict[str, object]:
        filename = file.filename or "uploaded-work"
        extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if extension in LEGACY_DOCUMENT_EXTENSIONS:
            # 97-2003 老格式无法安全解析，别让老师传上来再在展厅里炸掉。
            raise HTTPException(status_code=422, detail="请另存为 .docx / .pptx 后再上传")
        if extension not in UPLOAD_EXTENSIONS:
            raise HTTPException(status_code=422, detail="only .html, .zip, .pdf, .docx and .pptx files are supported")
        content = await file.read()
        limit = int(os.getenv("WORK_ARTIFACT_MAX_BYTES", str(50 * 1024 * 1024)))
        if not content or len(content) > limit:
            raise HTTPException(status_code=422, detail="uploaded project is empty or exceeds the size limit")
        is_document = extension in DOCUMENT_EXTENSIONS
        if is_document:
            try:
                validate_document_upload(filename, content)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            scan_upload(upload_scanner, content)
        except UnsafeUploadError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _register_upload(
            filename=filename, extension=extension, content=content,
            content_type=file.content_type or "", title=title, owner_user_id_raw=ownerUserId,
            publish_as_example=publishAsExample, submit_for_review=submitForReview, session=session,
        )

    @router.post("/upload-folder")
    async def upload_work_folder(
        files: list[UploadFile] = File(...),
        paths: list[str] = Form(...),
        title: str = Form(""),
        ownerUserId: str = Form(""),
        publishAsExample: bool = Form(False),
        submitForReview: bool = Form(True),
        session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin")),
    ) -> dict[str, object]:
        """整个文件夹上传：前端逐文件带相对路径，这里打包、入库、解包并挂上预览。

        为什么不让前端自己压 zip：前端要为此装一个 zip 库（或手写 deflate），
        多一个依赖只为省一个请求，不划算；而后端 ``zipfile`` 本来就在。
        """
        if len(files) != len(paths):
            raise HTTPException(status_code=422, detail="文件与路径数量不一致，请重新选择文件夹")
        if not files:
            raise HTTPException(status_code=422, detail="文件夹里没有文件")
        # 顶层目录名（webkitRelativePath 的第一段）不该成为网址的一部分，
        # 剥掉它，让 index.html 落在解包根目录，相对引用才不会整体错层。
        relative_paths = public_works.strip_shared_root(paths)
        payload: list[tuple[str, bytes]] = []
        total = 0
        for index, upload in enumerate(files):
            try:
                relative = public_works.safe_member(relative_paths[index])
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if relative is None:
                continue
            data = await upload.read()
            if not data:
                continue
            if len(data) > public_works.MAX_FILE_BYTES:
                raise HTTPException(status_code=422, detail=f"{relative} 超过单文件 25MB 上限")
            total += len(data)
            if total > public_works.MAX_TOTAL_BYTES:
                raise HTTPException(status_code=422, detail="文件夹超过 200MB 上限")
            try:
                scan_upload(upload_scanner, data)
            except UnsafeUploadError as exc:
                raise HTTPException(status_code=422, detail=f"{relative}：{exc}") from exc
            payload.append((relative, data))
        if not payload:
            raise HTTPException(status_code=422, detail="文件夹里没有可用的网页文件")
        archive = public_works.build_archive(payload)
        folder_name = (title.strip() or public_works.folder_name(paths) or "作品文件夹")[:80]
        return _register_upload(
            filename=f"{folder_name}.zip", extension="zip", content=archive,
            content_type="application/zip", title=title, owner_user_id_raw=ownerUserId,
            publish_as_example=publishAsExample, submit_for_review=submitForReview, session=session,
            unpack_folder=True,
        )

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
        subject: str | None = Query(default=None, description="学科筛选，不传表示全部"),
        purpose: str | None = Query(default=None, description="用途筛选，逗号分隔多值命中任一，不传表示全部"),
        session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin")),
    ) -> dict[str, object]:
        return {"works": [asset_payload(asset, include_content=False) for asset in catalog.list_for_review(session.organization_id, kind=kind, review_state=review_state, featured=featured, search=search, origin=origin, subject=subject, purpose=purpose) if can_manage_work(asset, session)]}

    @router.get("/showcase")
    def list_showcase(
        kind: str | None = Query(default=None),
        limit: int = Query(default=24, ge=1, le=100),
        sort: str = Query(default="featured", pattern="^(featured|newest|popular)$"),
        origin: str | None = Query(default=None, description="来源筛选：student / teacher_upload / platform，不传表示全部"),
        subject: str | None = Query(default=None, description="学科筛选，不传表示全部"),
        purpose: str | None = Query(default=None, description="用途筛选，逗号分隔多值命中任一，不传表示全部"),
        session: SessionContext = Depends(session_dependency),
    ) -> dict[str, object]:
        works = [asset for asset in catalog.list_showcase(session.organization_id, kind=kind, limit=100, sort=sort, origin=origin, subject=subject, purpose=purpose) if asset.visibility == "organization" or asset.owner_user_id == session.user_id]
        if sort == "popular":
            works.sort(key=lambda asset: (interaction_store.favorite_count(asset.asset_id), interaction_store.like_count(asset.asset_id), asset.featured, asset.asset_id), reverse=True)
        return {"works": [showcase_payload(asset, interaction_store, session.user_id) for asset in works[:limit]]}

    # NOTE: ``/works/trash`` must be registered before ``/works/{asset_id}`` —
    # FastAPI matches routes in registration order, otherwise "trash" would be
    # swallowed as an asset id.
    @router.get("/trash")
    def list_trashed_assets(
        limit: int = Query(default=200, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        session: SessionContext = Depends(require_role(session_dependency, "organization_admin", "platform_admin")),
    ) -> dict[str, object]:
        return {
            "works": [trash_payload(asset) for asset in catalog.list_deleted(session.organization_id, limit=limit, offset=offset)],
            "retentionDays": TRASH_RETENTION_DAYS,
            "offset": offset,
            "limit": limit,
        }

    # NOTE: ``/works/enrichment/*`` 必须注册在 ``/works/{asset_id}`` 之前，
    # 否则 "enrichment" 会被当成 asset id 吞掉（``/works/trash`` 已有同样提醒）。
    @router.post("/enrichment/batch")
    def batch_enrichment(request: EnrichmentBatchRequest, session: SessionContext = Depends(require_role(session_dependency, "organization_admin", "platform_admin"))) -> dict[str, object]:
        """批量排封面 / 简介 / 标题。``dryRun`` 只算不改。"""
        candidates = _batch_candidates(catalog, session.organization_id, request, can_manage=lambda asset: can_manage_work(asset, session))
        queued = 0
        skipped = 0
        items: list[dict[str, object]] = []
        for asset in candidates:
            if request.mode == "title":
                after, source = _normalized_title(asset)
                if after == asset.title:
                    skipped += 1
                    continue
                if not request.dryRun:
                    try:
                        catalog.update_metadata(asset.asset_id, session.organization_id, title=after[:120], title_source=source)
                    except KeyError:
                        skipped += 1
                        continue
                    if audit_log:
                        audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.title_normalized", target_type="creative_asset", target_id=asset.asset_id)
                items.append({"assetId": asset.asset_id, "before": asset.title, "after": after})
                queued += 1
                continue
            kinds = ["cover", "summary"] if request.mode == "both" else [request.mode]
            did_enqueue = False
            for kind in kinds:
                try:
                    outcome = enrichment.enqueue(asset, kind)
                except EnrichmentRejected:
                    continue
                did_enqueue = True
                items.append({"assetId": asset.asset_id, "kind": kind, "jobId": outcome.job_id})
                queued += 1
            if not did_enqueue:
                skipped += 1
        if not request.dryRun and queued:
            if audit_log:
                audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.enrichment_batch_queued", target_type="creative_asset", target_id=f"batch-{len(items)}")
        return {"queued": queued, "skipped": skipped, "dryRun": request.dryRun, "items": items}

    @router.get("/enrichment/stats")
    def enrichment_stats(session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        return enrichment.stats(session.organization_id)

    @router.get("/enrichment/jobs")
    def list_enrichment_jobs(
        state: str | None = Query(default=None, pattern="^(queued|running|succeeded|failed)$"),
        kind: str | None = Query(default=None, pattern="^(cover|summary)$"),
        limit: int = Query(default=100, ge=1, le=500),
        session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin")),
    ) -> dict[str, object]:
        jobs = enrichment_job_store.list_jobs(state=state, kind=kind, limit=limit)
        return {
            "jobs": [
                {
                    "jobId": job.job_id, "assetId": job.asset_id, "kind": job.kind, "state": job.state,
                    "attempts": job.attempts, "nextAttemptAt": job.next_attempt_at, "error": job.error,
                    "createdAt": job.created_at, "updatedAt": job.updated_at,
                }
                for job in jobs
            ],
            "states": list(JOB_STATES),
        }

    @router.post("/{asset_id}/enrichment/cover", status_code=202)
    def request_cover_enrichment(asset_id: str, request: EnrichmentRequest, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        try:
            asset = checked_work(asset_id, session, manage=True)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        try:
            outcome = enrichment.enqueue(asset, "cover", force=request.force, prompt_override=request.prompt.strip())
        except NoModelError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except DailyLimitError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except EnrichmentRejected as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {**outcome.payload(), "coverState": enrichment.cover_state(asset)}

    @router.post("/{asset_id}/enrichment/summary", status_code=202)
    def request_summary_enrichment(asset_id: str, request: EnrichmentRequest, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        try:
            asset = checked_work(asset_id, session, manage=True)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        try:
            outcome = enrichment.enqueue(asset, "summary", force=request.force)
        except NoModelError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except EnrichmentRejected as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {**outcome.payload(), "summaryState": enrichment.summary_state(asset)}

    @router.post("/{asset_id}/title/normalize")
    def normalize_asset_title(asset_id: str, request: TitleNormalizeRequest, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        try:
            asset = checked_work(asset_id, session, manage=True)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        after, source = _normalized_title(asset)
        looks = looks_like_filename(asset.title)
        applied = False
        if request.apply and after and after != asset.title:
            asset = catalog.update_metadata(asset_id, session.organization_id, title=after[:120], title_source=source)
            applied = True
            if audit_log:
                audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.title_normalized", target_type="creative_asset", target_id=asset_id)
        return {"before": asset.title, "after": after, "looksLikeFilename": looks, "applied": applied}

    @router.post("/{asset_id}/review")
    def review_asset(asset_id: str, request: ReviewAssetRequest, session: SessionContext = Depends(require_role(session_dependency, "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        try:
            asset = checked_work(asset_id, session, manage=True)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        try:
            if request.state == "approved":
                asset = machine.approve(asset, reviewed_version_id=request.reviewedVersionId, review_note=request.reviewNote, featured=request.featured, actor_id=session.user_id)
            elif asset.review_state == "approved":
                # 已发布作品的下架走 M8：设计文档漏了这条，而管理端「下架」按钮对
                # approved 一直存在，走 M5 会因「必须 pending」前置检查 409。
                asset = machine.takedown(asset, review_note=request.reviewNote, actor_id=session.user_id)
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

    @router.post("/{asset_id}/resubmit")
    def resubmit_work(asset_id: str, session: SessionContext = Depends(require_role(session_dependency, "student", "teacher", "organization_admin", "platform_admin"))) -> dict[str, object]:
        """M6 + M2：submitted/rejected → draft → submitted，一次调用完成重新送审。

        驳回后没有这条路径时，``approve`` 会以 N3 拒绝（必须先 resubmit→submit），
        后台就只剩「删除重传」一条路。两次落库合并到一次请求里，中间没有可失败的间隙。
        """
        try:
            asset = catalog.get(asset_id, session.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        if not can_manage_work(asset, session):
            raise HTTPException(status_code=403, detail="work access denied")
        try:
            returned = machine.resubmit(asset)
            resubmitted = machine.submit(returned, actor_id=session.user_id)
        except IllegalTransition as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.resubmitted", target_type="creative_asset", target_id=asset_id)
        return asset_payload(resubmitted)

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
        summary_text = request.summary.strip() if request.summary is not None else None
        if summary_text is not None and not summary_text:
            raise HTTPException(status_code=422, detail="summary cannot be blank")
        # 分类受控校验：学科单值、用途可逗号分隔多值；空串=清空，每个非空值必须在词表内。
        subject_text = request.subject.strip() if request.subject is not None else None
        purpose_text = request.purpose.strip() if request.purpose is not None else None
        if subject_text and subject_text not in WORK_SUBJECTS:
            raise HTTPException(status_code=422, detail="unsupported subject")
        if purpose_text:
            purpose_items = [p.strip() for p in purpose_text.replace("、", ",").split(",") if p.strip()]
            if any(p not in WORK_PURPOSES for p in purpose_items):
                raise HTTPException(status_code=422, detail="unsupported purpose")
        try:
            current = checked_work(asset_id, session, manage=True)
            grade_min = request.gradeMin if request.gradeMin is not None else current.grade_min
            grade_max = request.gradeMax if request.gradeMax is not None else current.grade_max
            if grade_min > grade_max:
                raise HTTPException(status_code=422, detail="minimum grade cannot exceed maximum grade")
            # 手改标题 → title_source='manual'，这样批量提纯不会再把老师的标题改回去。
            manual_title = request.title.strip() if request.title is not None else None
            asset = catalog.update_metadata(
                asset_id,
                session.organization_id,
                title=manual_title,
                preview_url=request.previewUrl.strip() if request.previewUrl is not None else None,
                cover_url=request.coverUrl.strip() if request.coverUrl is not None else None,
                process_steps=steps,
                grade_min=grade_min,
                grade_max=grade_max,
                visibility=request.visibility,
                is_example=request.isExample,
                # 手改简介 → 自动锁定，否则下一次自动生成会把老师刚写的字盖掉。
                summary=summary_text,
                summary_source="manual" if summary_text is not None else None,
                summary_locked=True if summary_text is not None else request.summaryLocked,
                cover_locked=request.coverLocked,
                title_source="manual" if manual_title is not None else None,
                subject=subject_text,
                purpose=purpose_text,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.summary_edited" if summary_text is not None else "work.metadata_updated", target_type="creative_asset", target_id=asset_id)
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
            # 自动生成的封面存的是 ``/generated-assets/cover-xxx.webp``，不在
            # ShowcaseMediaStore 里。这里回退到 generated 文件，否则 AI 封面在
            # 登录态详情页里 404，只有匿名展厅能看——两边不一致最难排查。
            generated = _generated_cover_fallback(asset, slot) if slot == "cover" else None
            if generated is None:
                raise HTTPException(status_code=404, detail="showcase media not found") from exc
            content, content_type = generated
            return Response(content, media_type=content_type, headers={"Cache-Control": "no-store"})
        try:
            content = showcase_media_store.read(media)
        except FileNotFoundError as missing:
            # The record survived but the blob did not: that is a missing file,
            # not a server bug, so it must not surface as a 500.
            raise HTTPException(status_code=404, detail="展示媒体文件缺失") from missing
        return Response(content, media_type=media.content_type, headers={"Content-Disposition": attachment_disposition(media.filename, "inline")})

    @router.get("/{asset_id}/document")
    def read_document(asset_id: str, session: SessionContext = Depends(session_dependency)) -> Response:
        """课件内联读取（``Content-Disposition: inline`` 供 iframe 直接预览）。"""
        asset, artifact, content = _document_payload(asset_id, session)
        extension = _extension_of(artifact.filename)
        return Response(
            content,
            media_type=DOCUMENT_MEDIA_TYPES.get(extension, "application/octet-stream"),
            headers={"Content-Disposition": attachment_disposition(artifact.filename, "inline")},
        )

    @router.get("/{asset_id}/document/outline")
    def read_document_outline(asset_id: str, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        """课件大纲：pptx 按页、docx 当单页、pdf 空大纲。"""
        asset, artifact, content = _document_payload(asset_id, session)
        return extract_outline(content, _extension_of(artifact.filename))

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
        # 解包出来的静态目录也要一起清：只删库里那行，文件会永远留在磁盘上，
        # 而且同编号再传一次会读到上一件作品的旧文件。
        public_store.remove(asset_id)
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
                    asset = machine.approve(asset, reviewed_version_id="", review_note=request.reviewNote, featured=request.featured, actor_id=session.user_id)
                elif asset.review_state == "approved":
                    asset = machine.takedown(asset, review_note=request.reviewNote, actor_id=session.user_id)
                else:
                    asset = machine.reject(asset, review_note=request.reviewNote, featured=request.featured, actor_id=session.user_id)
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


def _extension_of(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""


def _generated_cover_fallback(asset: CreativeAsset, slot: str) -> tuple[bytes, str] | None:
    """``/works/{id}/media/cover`` 在 ShowcaseMediaStore 未命中时的回退。

    自动生成的封面落在 ``/generated-assets/cover-<hex>.webp``，不属于展示媒体库。
    回退只认 ``/generated-assets/`` 白名单后缀，且文件名不允许带路径分隔符，
    防止用 ``../`` 读到生成目录以外的东西。
    """
    if slot != "cover":
        return None
    url = (asset.cover_url or "").strip()
    if "/generated-assets/" not in url:
        return None
    filename = url.rsplit("/", 1)[-1].split("?", 1)[0].split("#", 1)[0]
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        return None
    extension = _extension_of(filename)
    media_type = {
        "webp": "image/webp", "png": "image/png", "jpg": "image/jpeg",
        "jpeg": "image/jpeg", "gif": "image/gif",
    }.get(extension)
    if media_type is None:
        return None
    from pathlib import Path

    path = Path(os.getenv("GENERATED_ASSET_STORAGE_PATH", "var/generated-assets")) / filename
    try:
        if not path.is_file():
            return None
        return path.read_bytes(), media_type
    except OSError:
        return None


def _normalized_title(asset: CreativeAsset) -> tuple[str, str]:
    """给一件作品算「提纯后的标题」。

    优先用上传时的原始文件名（``origin_ref``）——那才是机器名的真正来源；
    标题本身已经像人写的时候直接用标题。
    """
    origin_ref = (asset.origin_ref or "").strip()
    if origin_ref and looks_like_filename(asset.title or ""):
        title, source = normalize_title(origin_ref)
        if title:
            return title, source
    title, source = normalize_title(asset.title or "")
    return (title or asset.title), source


def _batch_candidates(catalog: CreativeAssetCatalog, organization_id: str, request: "EnrichmentBatchRequest", *, can_manage) -> list[CreativeAsset]:
    """按显式 id 列表或 scope 挑出批量操作的对象。"""
    if request.assetIds:
        picked: list[CreativeAsset] = []
        for asset_id in dict.fromkeys(request.assetIds):
            try:
                asset = catalog.get(asset_id, organization_id)
            except KeyError:
                continue
            if can_manage(asset):
                picked.append(asset)
        return picked[: request.limit]
    scope = request.scope or EnrichmentBatchScope()
    selected: list[CreativeAsset] = []
    for asset in catalog.list_organization(organization_id):
        if not can_manage(asset):
            continue
        if scope.kind and asset.kind != scope.kind:
            continue
        if scope.origin and asset.origin != scope.origin:
            continue
        if scope.workState and asset.work_state != scope.workState:
            continue
        if scope.missingOnly:
            has_cover = bool(asset.cover_url) or (asset.cover_source or "none") != "none"
            if request.mode == "cover" and has_cover:
                continue
            if request.mode == "summary" and asset.summary:
                continue
            if request.mode == "both" and has_cover and asset.summary:
                continue
            if request.mode == "title" and _normalized_title(asset)[0] == asset.title:
                continue
        selected.append(asset)
        if len(selected) >= request.limit:
            break
    return selected


def _cover_media_url(asset: CreativeAsset) -> str:
    """作品封面的稳定取图地址；没有可读封面时返回空串。

    ``coverMediaUrl`` 一旦无条件给值，会把前端四级回退堵死在第一级：
    ``<img>`` 拿到 404 → 取图结果为空 → 既不会退到「图片本体当封面」，
    也不会退到「视频首帧」，连网页预览与渐变海报都轮不到，只剩灰底占位块。
    刚上传还没生成封面的作品、自动生图失败的作品会一直卡在这个状态。

    所以只在该地址**确实读得到图**时才给出：

    - 老师在展示媒体库里上传的封面 → 地址本身就是 ``/works/{id}/media/cover``；
    - 自动生成的封面（``/generated-assets/cover-*.webp``）→ 由媒体端点回退读取。

    外链与其他相对路径（``/imported/...``）不用 media 端点也能直接访问，
    原样交回 ``coverUrl`` 就好；硬派一个 media 地址只会 404。
    """
    url = (asset.cover_url or "").strip()
    if not url:
        return ""
    if url.startswith(f"/works/{asset.asset_id}/media/cover"):
        return url
    if "/generated-assets/" in url:
        return f"/works/{asset.asset_id}/media/cover"
    return ""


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
        "kind": asset.kind, "title": asset.title, "prompt": asset.prompt,
        # 整包作品出站时换成带签名的地址（见 public_works.display_preview_url）：
        # 库里仍存干净地址，签名每次现算，子资源才能跟着目录继承令牌。
        "previewUrl": public_works.display_preview_url(asset.asset_id, asset.preview_url),
        "reviewState": asset.review_state, "workState": asset.work_state, "featured": asset.featured, "coverUrl": asset.cover_url,
        "processSteps": list(asset.process_steps), "gradeMin": asset.grade_min, "gradeMax": asset.grade_max,
        "visibility": asset.visibility, "isExample": asset.is_example,
        "lyrics": asset.lyrics, "durationSeconds": asset.duration_seconds,
        "content": asset.content if inline else "",
        "contentAvailable": has_content,
        "contentUrl": f"/works/{asset.asset_id}/content" if has_content and not inline else "",
        "versionId": asset.version_id, "reviewedVersionId": asset.reviewed_version_id,
        # 审核意见。作品被驳回时老师/学生要看的就是这句话，不出载荷等于让他们
        # 只看到一个「已退回」，不知道该改什么（课程侧一直有 reviewNote，作品侧漏了）。
        "reviewNote": asset.review_note,
        "deletedAt": asset.deleted_at, "deletedBy": asset.deleted_by, "deletedReason": asset.deleted_reason,
        # 来源出处，与「是否作为示例展示」的 isExample 是两个独立维度。
        "origin": asset.origin, "originRef": asset.origin_ref,
        # 富化字段。``coverUrl`` 保持原始存储值不变（后台编辑表单要回写），
        # 另外给一个稳定的 ``coverMediaUrl`` 供前端 <img> 直接取用。
        "summary": asset.summary,
        "summarySource": asset.summary_source,
        "coverSource": asset.cover_source,
        "coverPrompt": asset.cover_prompt,
        "coverLocked": asset.cover_locked,
        "summaryLocked": asset.summary_locked,
        "titleSource": asset.title_source,
        "coverError": asset.cover_error,
        # 作品分类（学科 + 用途），展示墙与管理端共用。
        "subject": asset.subject, "purpose": asset.purpose,
        # 只在真有可读封面时给，否则留空让前端走二三四级回退（见 _cover_media_url）。
        "coverMediaUrl": _cover_media_url(asset),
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
