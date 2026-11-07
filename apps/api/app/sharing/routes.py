from datetime import datetime, timedelta, timezone
import os

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from apps.api.app.auth.dependencies import require_session
from apps.api.app.auth.access import TeachingAccess
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.auth.service import AuthService, SessionContext
from apps.api.app.audit.service import AuditLog
from apps.api.app.projects.catalog import CreativeAssetCatalog, is_published
from apps.api.app.projects.asset_routes import asset_payload
from apps.api.app.projects.showcase_media import ShowcaseMediaStore
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from .links import ShareLinkService, share_url_for
from apps.api.app.media.files import GeneratedFileAccess


class CreateShareRequest(BaseModel):
    assetId: str
    expiresInHours: int = Field(default=72, ge=1, le=24 * 30)
    allowDownload: bool = False


def share_is_publishable(asset) -> bool:
    """三态分离（R24）：对外公开可分享的复合判定——已提交 + 审核通过 + 机构可见。

    取代原先仅看 ``review_state == "approved"`` 的写法：草稿（work_state=draft）
    即使带着 approved 这类非法组合也不对外可见，从源头堵住分享外泄（设计 3.5 B5）。
    """
    return is_published(asset)


def create_share_router(auth_service: AuthService, links: ShareLinkService, assets: CreativeAssetCatalog, media_store: ShowcaseMediaStore | None = None, artifact_store: WorkArtifactStore | None = None, classrooms: AssistanceManager | None = None, generated_files: GeneratedFileAccess | None = None, audit_log: AuditLog | None = None) -> APIRouter:
    router = APIRouter(prefix="/shares", tags=["shares"])
    session_dependency = require_session(auth_service)
    showcase_media = media_store or ShowcaseMediaStore(os.getenv("SHOWCASE_MEDIA_STORAGE_PATH", "var/showcase-media"))
    access = TeachingAccess(auth_service, classrooms)

    @router.post("")
    def create_share(request: CreateShareRequest, session: SessionContext = Depends(session_dependency)) -> dict[str, object]:
        try:
            asset = assets.get(request.assetId, session.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        if asset.owner_user_id != session.user_id and session.role not in {"teacher", "organization_admin", "platform_admin"}:
            raise HTTPException(status_code=403, detail="work access denied")
        if session.role == "teacher" and asset.owner_user_id != session.user_id:
            access.require_student(session, asset.owner_user_id)
        # 三态分离（R25）：草稿（work_state=draft）或未通过审核的作品都不得生成公开链接，
        # 否则「上传即 approved」之外又多一条绕过审核的外泄路径。
        if asset.work_state != "submitted" or asset.review_state != "approved":
            raise HTTPException(status_code=409, detail="work must be submitted and approved before sharing")
        # A private work is explicitly "not for outsiders": it must never gain a
        # public link, otherwise the visibility flag would be meaningless.
        if asset.visibility != "organization":
            raise HTTPException(status_code=422, detail="作品未设为机构可见，不能生成公开分享链接")
        link = links.create(asset.asset_id, expires_at=datetime.now(timezone.utc) + timedelta(hours=request.expiresInHours), allow_download=request.allowDownload, organization_id=session.organization_id, owner_user_id=session.user_id)
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.share_created", target_type="share_link", target_id=link.token)
        return {"token": link.token, "shareUrl": share_url_for(link.token), "expiresAt": link.expires_at.isoformat(), "allowDownload": link.allow_download}

    @router.post("/{token}/revoke")
    def revoke_share(token: str, session: SessionContext = Depends(session_dependency)) -> dict[str, str]:
        try:
            link = links.get(token)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="share link not found") from exc
        if link.organization_id != session.organization_id:
            raise HTTPException(status_code=404, detail="share link not found")
        if link.owner_user_id != session.user_id and session.role not in {"teacher", "organization_admin", "platform_admin"}:
            raise HTTPException(status_code=403, detail="share access denied")
        if session.role == "teacher" and link.owner_user_id != session.user_id:
            try:
                asset = assets.get(link.project_id, session.organization_id)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail="work not found") from exc
            access.require_student(session, asset.owner_user_id)
        links.revoke(token)
        if audit_log:
            audit_log.record(organization_id=session.organization_id, actor_id=session.user_id, action="work.share_revoked", target_type="share_link", target_id=token)
        return {"token": token, "status": "revoked"}

    @router.get("/public/{token}")
    def public_share(token: str) -> dict[str, object]:
        if not links.is_accessible(token):
            raise HTTPException(status_code=404, detail="share link is unavailable")
        link = links.get(token)
        try:
            asset = assets.get(link.project_id, link.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        # Re-checked on every visit: revoking or hiding the work kills the link.
        if not share_is_publishable(asset):
            raise HTTPException(status_code=404, detail="share link is unavailable")
        # 大件 content（真实库单件最大 58 MB）不内联进分享响应，改由
        # /shares/public/{token}/content 按需返回，避免公开页一次性下载超大 JSON。
        work = asset_payload(asset, include_content=False)
        if generated_files:
            for field, slot in (("previewUrl", "preview"), ("coverUrl", "cover")):
                if generated_files.is_generated_url(str(work[field])):
                    work[field] = f"/shares/public/{token}/media/{slot}"
        has_artifact_html = False
        if asset.kind == "webpage" and artifact_store is not None:
            try:
                artifact = artifact_store.get(asset.asset_id, link.organization_id)
                has_artifact_html = artifact.content_type == "text/html"
            except (KeyError, FileNotFoundError):
                pass
        if asset.content or has_artifact_html:
            work["contentAvailable"] = True
            work["contentUrl"] = f"/shares/public/{token}/content"
        return {"work": work, "allowDownload": link.allow_download}

    @router.get("/public/{token}/content")
    def public_share_content(token: str) -> Response:
        if not links.is_accessible(token):
            raise HTTPException(status_code=404, detail="share link is unavailable")
        link = links.get(token)
        try:
            asset = assets.get(link.project_id, link.organization_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="work not found") from exc
        # 每次访问都复核：撤销链接、草稿化或下架都会让内容立刻不可取。
        if not share_is_publishable(asset):
            raise HTTPException(status_code=404, detail="share link is unavailable")
        headers = {"Cache-Control": "no-store"}
        if asset.content:
            return Response(asset.content, media_type="text/plain; charset=utf-8", headers=headers)
        if asset.kind == "webpage" and artifact_store is not None:
            try:
                artifact = artifact_store.get(asset.asset_id, link.organization_id)
                if artifact.content_type == "text/html":
                    return Response(artifact_store.read(artifact).decode("utf-8"), media_type="text/plain; charset=utf-8", headers=headers)
            except (KeyError, FileNotFoundError, UnicodeDecodeError):
                pass
        raise HTTPException(status_code=404, detail="work content not found")

    @router.get("/public/{token}/media/{slot}")
    def public_share_media(token: str, slot: str) -> Response:
        if slot not in {"cover", "preview"} or not links.is_accessible(token):
            raise HTTPException(status_code=404, detail="share media not found")
        link = links.get(token)
        asset = None
        try:
            asset = assets.get(link.project_id, link.organization_id)
            if not share_is_publishable(asset):
                raise KeyError(link.project_id)
            media = showcase_media.get(asset.asset_id, link.organization_id, slot)
            content = showcase_media.read(media)
        except (KeyError, FileNotFoundError) as exc:
            if generated_files and asset is not None and share_is_publishable(asset):
                try:
                    url = asset.preview_url if slot == "preview" else asset.cover_url
                    return generated_files.response(generated_files.asset_file(asset, url), public=True)
                except (KeyError, OSError, ValueError):
                    pass
            raise HTTPException(status_code=404, detail="share media not found") from exc
        return Response(content, media_type=media.content_type, headers={"Cache-Control": "no-store"})

    return router
