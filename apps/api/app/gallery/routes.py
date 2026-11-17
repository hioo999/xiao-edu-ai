"""Anonymous, read-only gallery for open days and classroom demos.

A visitor can browse teacher-approved works without signing in. Only works that
pass ``is_published`` are visible, no author / organization identifiers are
returned, and there are no write endpoints. Generated media is served through a
per-work allow-list so a draft image can never leak through a guessed filename.

封面有**两个来源**，两者都必须能从匿名侧读到：

* 自动生成的 ``/generated-assets/cover-xxx.webp``（公开静态文件）；
* 老师手传的 ``/works/{id}/media/cover``（走 ``ShowcaseMediaStore``，需鉴权）。

第二种以前是原样返回的，匿名访客请求必然 401——**老师手动上传的封面在展厅里
本来就是坏的**。现在两种来源统一输出成 ``/gallery/works/{id}/media/{slot}``，
由本路由代理读取。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from apps.api.app.media.files import GeneratedFileAccess
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from apps.api.app.projects.catalog import CreativeAsset, CreativeAssetCatalog, is_published, normalize_purpose_filter, purpose_values
from apps.api.app.projects.documents import extract_outline
from apps.api.app.projects.showcase_media import ShowcaseMediaStore

MEDIA_KINDS = {"image", "video", "music"}
LEGACY_HOSTS = ("://127.0.0.1", "://localhost")

DOCUMENT_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def _generated_filename(url: str) -> str:
    return url.rsplit("/", 1)[-1].split("?", 1)[0].split("#", 1)[0]


def _is_generated(url: str) -> bool:
    return "/generated-assets/" in url


def _is_showcase_media_url(asset: CreativeAsset, url: str, slot: str) -> bool:
    """``/works/{asset_id}/media/{slot}`` 是老师手传展示媒体的唯一形状。"""
    return url == f"/works/{asset.asset_id}/media/{slot}"


def _public_media_url(asset: CreativeAsset, slot: str, files: GeneratedFileAccess | None, showcase_media: ShowcaseMediaStore | None = None) -> str:
    """Return a visitor-safe media URL, or '' when the underlying file is gone."""
    url = (asset.preview_url if slot == "preview" else asset.cover_url) or ""
    if not url:
        return ""
    # Historical rows still point at a dev loopback host. Even when the file
    # survives on the server, that URL can never load in a visitor's browser.
    if any(host in url for host in LEGACY_HOSTS):
        return ""
    if _is_showcase_media_url(asset, url, slot):
        # 手传封面必须由 gallery 代理：原路径要求登录，匿名直取必然 401。
        if showcase_media is not None:
            try:
                showcase_media.get(asset.asset_id, asset.organization_id, slot)
            except KeyError:
                return ""
        return f"/gallery/works/{asset.asset_id}/media/{slot}"
    if _is_generated(url):
        if files is None:
            return ""
        try:
            files.resolve(_generated_filename(url))
        except (KeyError, OSError, ValueError):
            return ""
        return f"/gallery/works/{asset.asset_id}/media/{slot}"
    return url


def _playable_url(asset: CreativeAsset, preview_url: str) -> str:
    """Webpages prefer their real static URL; otherwise stream the stored HTML."""
    if asset.kind != "webpage":
        return ""
    if preview_url:
        return preview_url
    if asset.content:
        return f"/gallery/works/{asset.asset_id}/content"
    return ""


def _payload(asset: CreativeAsset, files: GeneratedFileAccess | None, showcase_media: ShowcaseMediaStore | None = None) -> dict[str, object]:
    preview = _public_media_url(asset, "preview", files, showcase_media)
    cover = _public_media_url(asset, "cover", files, showcase_media)
    payload: dict[str, object] = {
        "assetId": asset.asset_id,
        "kind": asset.kind,
        "title": asset.title,
        "prompt": asset.prompt,
        "summary": asset.summary,
        "coverSource": asset.cover_source,
        "gradeMin": asset.grade_min,
        "gradeMax": asset.grade_max,
        "featured": asset.featured,
        "origin": asset.origin,
        "subject": asset.subject,
        "purpose": asset.purpose,
        "previewUrl": preview,
        "coverUrl": cover,
        "playUrl": _playable_url(asset, preview),
        "lyrics": asset.lyrics if asset.kind == "music" else "",
        "durationSeconds": asset.duration_seconds,
    }
    if asset.kind == "document":
        payload["playUrl"] = ""
        payload["documentUrl"] = f"/gallery/works/{asset.asset_id}/document"
        payload["outlineUrl"] = f"/gallery/works/{asset.asset_id}/document/outline"
    return payload


def _displayable(asset: CreativeAsset, files: GeneratedFileAccess | None, showcase_media: ShowcaseMediaStore | None = None) -> bool:
    if asset.kind in MEDIA_KINDS:
        return bool(_public_media_url(asset, "preview", files, showcase_media) or _public_media_url(asset, "cover", files, showcase_media))
    if asset.kind == "webpage":
        return bool(_public_media_url(asset, "preview", files, showcase_media) or asset.content)
    if asset.kind == "document":
        # 课件还没有封面时也要上墙：展厅里由前端画渐变海报兜底，
        # 否则「上传成功但展厅里没有」是最难解释给老师听的一种状态。
        return True
    return bool(asset.content or asset.prompt)


def create_gallery_router(
    assets: CreativeAssetCatalog,
    generated_files: GeneratedFileAccess | None = None,
    showcase_media: ShowcaseMediaStore | None = None,
    artifacts: WorkArtifactStore | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/gallery", tags=["public-gallery"])

    def all_works() -> list[CreativeAsset]:
        # Re-checked on every request: unpublishing a work removes it at once.
        published = [asset for asset in assets.list_published() if is_published(asset)]
        return [asset for asset in published if _displayable(asset, generated_files, showcase_media)]

    def one_work(asset_id: str) -> CreativeAsset:
        for asset in all_works():
            if asset.asset_id == asset_id:
                return asset
        raise HTTPException(status_code=404, detail="work not found")

    def document_of(asset: CreativeAsset):
        if artifacts is None:
            raise HTTPException(status_code=404, detail="work document not found")
        try:
            artifact = artifacts.get(asset.asset_id, asset.organization_id)
            content = artifacts.read(artifact)
        except (KeyError, FileNotFoundError, OSError):
            raise HTTPException(status_code=404, detail="work document not found") from None
        extension = artifact.filename.rsplit(".", 1)[-1].lower() if "." in artifact.filename else ""
        return artifact, content, extension

    @router.get("/works")
    def list_works(
        kind: str | None = Query(default=None),
        subject: str | None = Query(default=None),
        purpose: str | None = Query(default=None),
    ) -> dict[str, object]:
        items = all_works()
        if kind and kind != "all":
            items = [asset for asset in items if asset.kind == kind]
        if subject and subject != "all":
            items = [asset for asset in items if asset.subject == subject]
        if purpose and purpose != "all":
            wanted = normalize_purpose_filter(purpose)
            if wanted:
                items = [asset for asset in items if purpose_values(asset.purpose) & wanted]
        items.sort(key=lambda asset: (not asset.featured, asset.asset_id))
        return {"works": [_payload(asset, generated_files, showcase_media) for asset in items], "total": len(items)}

    @router.get("/works/{asset_id}")
    def get_work(asset_id: str) -> dict[str, object]:
        return {"work": _payload(one_work(asset_id), generated_files, showcase_media)}

    @router.get("/works/{asset_id}/content")
    def get_content(asset_id: str) -> Response:
        asset = one_work(asset_id)
        if asset.kind != "webpage" or not asset.content:
            raise HTTPException(status_code=404, detail="work content not found")
        # Served as text/html so an iframe can stream even a 58 MB single-file
        # game instead of forcing the parent page to hold it in a JS string.
        return Response(
            asset.content,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @router.get("/works/{asset_id}/media/{slot}")
    def get_media(asset_id: str, slot: str) -> Response:
        if slot not in {"preview", "cover"}:
            raise HTTPException(status_code=404, detail="work media not found")
        # is_published 由 one_work 强制校验：未发布作品的媒体不会被代理出去。
        asset = one_work(asset_id)
        url = asset.preview_url if slot == "preview" else asset.cover_url
        if not url or any(host in url for host in LEGACY_HOSTS):
            raise HTTPException(status_code=404, detail="work media not found")
        if _is_showcase_media_url(asset, url, slot):
            if showcase_media is None:
                raise HTTPException(status_code=404, detail="work media not found")
            try:
                media = showcase_media.get(asset.asset_id, asset.organization_id, slot)
                content = showcase_media.read(media)
            except (KeyError, FileNotFoundError, OSError, ValueError) as exc:
                raise HTTPException(status_code=404, detail="work media not found") from exc
            return Response(content, media_type=media.content_type, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        if not _is_generated(url):
            raise HTTPException(status_code=404, detail="work media not found")
        if generated_files is None:
            raise HTTPException(status_code=404, detail="work media not found")
        try:
            # resolve() enforces the extension allow-list, rejects traversal and
            # symlinks, and confirms the file exists inside the generated root.
            path = generated_files.resolve(_generated_filename(url))
        except (KeyError, OSError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="work media not found") from exc
        return generated_files.response(path, public=True)

    @router.get("/works/{asset_id}/document")
    def get_document(asset_id: str) -> Response:
        asset = one_work(asset_id)
        if asset.kind != "document":
            raise HTTPException(status_code=404, detail="work document not found")
        artifact, content, extension = document_of(asset)
        return Response(
            content,
            media_type=DOCUMENT_MEDIA_TYPES.get(extension, "application/octet-stream"),
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                # 匿名访问只能内联看，不给下载文件名。
                "Content-Disposition": "inline",
            },
        )

    @router.get("/works/{asset_id}/document/outline")
    def get_document_outline(asset_id: str) -> dict[str, object]:
        asset = one_work(asset_id)
        if asset.kind != "document":
            raise HTTPException(status_code=404, detail="work document not found")
        _artifact, content, extension = document_of(asset)
        return extract_outline(content, extension)

    return router
