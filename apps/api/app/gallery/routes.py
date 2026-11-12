"""Anonymous, read-only gallery for open days and classroom demos.

A visitor can browse teacher-approved works without signing in. Only works that
pass ``is_published`` are visible, no author / organization identifiers are
returned, and there are no write endpoints. Generated media is served through a
per-work allow-list so a draft image can never leak through a guessed filename.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from apps.api.app.media.files import GeneratedFileAccess
from apps.api.app.projects.catalog import CreativeAsset, CreativeAssetCatalog, is_published

MEDIA_KINDS = {"image", "video", "music"}
LEGACY_HOSTS = ("://127.0.0.1", "://localhost")


def _generated_filename(url: str) -> str:
    return url.rsplit("/", 1)[-1].split("?", 1)[0].split("#", 1)[0]


def _is_generated(url: str) -> bool:
    return "/generated-assets/" in url


def _public_media_url(asset: CreativeAsset, slot: str, files: GeneratedFileAccess | None) -> str:
    """Return a visitor-safe media URL, or '' when the underlying file is gone."""
    url = (asset.preview_url if slot == "preview" else asset.cover_url) or ""
    if not url:
        return ""
    # Historical rows still point at a dev loopback host. Even when the file
    # survives on the server, that URL can never load in a visitor's browser.
    if any(host in url for host in LEGACY_HOSTS):
        return ""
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


def _payload(asset: CreativeAsset, files: GeneratedFileAccess | None) -> dict[str, object]:
    preview = _public_media_url(asset, "preview", files)
    cover = _public_media_url(asset, "cover", files)
    return {
        "assetId": asset.asset_id,
        "kind": asset.kind,
        "title": asset.title,
        "prompt": asset.prompt,
        "gradeMin": asset.grade_min,
        "gradeMax": asset.grade_max,
        "featured": asset.featured,
        "origin": asset.origin,
        "previewUrl": preview,
        "coverUrl": cover,
        "playUrl": _playable_url(asset, preview),
        "lyrics": asset.lyrics if asset.kind == "music" else "",
        "durationSeconds": asset.duration_seconds,
    }


def _displayable(asset: CreativeAsset, files: GeneratedFileAccess | None) -> bool:
    if asset.kind in MEDIA_KINDS:
        return bool(_public_media_url(asset, "preview", files) or _public_media_url(asset, "cover", files))
    if asset.kind == "webpage":
        return bool(_public_media_url(asset, "preview", files) or asset.content)
    return bool(asset.content or asset.prompt)


def create_gallery_router(
    assets: CreativeAssetCatalog,
    generated_files: GeneratedFileAccess | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/gallery", tags=["public-gallery"])

    def all_works() -> list[CreativeAsset]:
        # Re-checked on every request: unpublishing a work removes it at once.
        published = [asset for asset in assets.list_published() if is_published(asset)]
        return [asset for asset in published if _displayable(asset, generated_files)]

    def one_work(asset_id: str) -> CreativeAsset:
        for asset in all_works():
            if asset.asset_id == asset_id:
                return asset
        raise HTTPException(status_code=404, detail="work not found")

    @router.get("/works")
    def list_works(kind: str | None = Query(default=None)) -> dict[str, object]:
        items = all_works()
        if kind and kind != "all":
            items = [asset for asset in items if asset.kind == kind]
        items.sort(key=lambda asset: (not asset.featured, asset.asset_id))
        return {"works": [_payload(asset, generated_files) for asset in items], "total": len(items)}

    @router.get("/works/{asset_id}")
    def get_work(asset_id: str) -> dict[str, object]:
        return {"work": _payload(one_work(asset_id), generated_files)}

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
        if slot not in {"preview", "cover"} or generated_files is None:
            raise HTTPException(status_code=404, detail="work media not found")
        asset = one_work(asset_id)
        url = asset.preview_url if slot == "preview" else asset.cover_url
        if not url or not _is_generated(url) or any(host in url for host in LEGACY_HOSTS):
            raise HTTPException(status_code=404, detail="work media not found")
        try:
            # resolve() enforces the extension allow-list, rejects traversal and
            # symlinks, and confirms the file exists inside the generated root.
            path = generated_files.resolve(_generated_filename(url))
        except (KeyError, OSError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="work media not found") from exc
        return generated_files.response(path, public=True)

    return router
