"""Anonymous demo gallery: publication gate, field redaction, dead links, HTML."""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.testclient import TestClient

from apps.api.app.gallery.routes import create_gallery_router
from apps.api.app.projects.catalog import CreativeAssetCatalog


class FakeGeneratedFiles:
    """Minimal stand-in exposing only what the gallery router touches."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, filename: str) -> Path:
        if "/" in filename or "\\" in filename or not filename.endswith(".jpeg"):
            raise KeyError(filename)
        path = self.root / filename
        if not path.is_file():
            raise KeyError(filename)
        return path

    def response(self, path: Path, *, public: bool = False) -> Response:
        return Response(path.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


def seed(
    catalog: CreativeAssetCatalog,
    *,
    kind: str,
    preview_url: str = "",
    content: str = "",
    published: bool = True,
) -> str:
    """Create one work and return the id the catalog actually assigned."""
    asset = catalog.create(
        project_id="p-" + uuid.uuid4().hex,
        organization_id="org-001",
        owner_user_id="student-1",
        kind=kind,
        title="示例作品",
        preview_url=preview_url,
        prompt="一只小火箭",
        content=content,
    )
    if published:
        with sqlite3.connect(catalog._storage_path) as connection:
            connection.execute(
                "update creative_assets set work_state='submitted', review_state='approved', visibility='organization' where asset_id=?",
                (asset.asset_id,),
            )
    return asset.asset_id


def unpublish(catalog: CreativeAssetCatalog, asset_id: str) -> None:
    with sqlite3.connect(catalog._storage_path) as connection:
        connection.execute("update creative_assets set visibility='private' where asset_id=?", (asset_id,))


@pytest.fixture
def env(tmp_path):
    catalog = CreativeAssetCatalog(tmp_path / "platform.db")
    files = FakeGeneratedFiles(tmp_path / "generated-assets")
    (tmp_path / "generated-assets" / "live.jpeg").write_bytes(b"fake-jpeg")
    app = FastAPI()
    app.include_router(create_gallery_router(catalog, files))
    return catalog, files, TestClient(app)


def test_gallery_only_lists_published_and_displayable_works(env) -> None:
    catalog, _, client = env
    live = seed(catalog, kind="webpage", content="<h1>game</h1>")
    seed(catalog, kind="webpage", content="<h1>draft</h1>", published=False)
    seed(catalog, kind="webpage", content="")

    body = client.get("/gallery/works").json()
    assert body["total"] == 1
    assert [item["assetId"] for item in body["works"]] == [live]


def test_gallery_response_never_exposes_author_or_content(env) -> None:
    catalog, _, client = env
    live = seed(catalog, kind="webpage", content="<h1>game</h1>")

    work = client.get("/gallery/works").json()["works"][0]
    for forbidden in ("ownerUserId", "organizationId", "content", "reviewState", "workState", "visibility", "versionId", "deletedBy"):
        assert forbidden not in work
    assert work["playUrl"] == f"/gallery/works/{live}/content"
    assert set(work) >= {"assetId", "kind", "title", "prompt", "playUrl"}


def test_dead_generated_image_is_hidden_but_live_one_is_proxied(env) -> None:
    catalog, _, client = env
    seed(catalog, kind="image", preview_url="http://127.0.0.1:8000/generated-assets/missing.jpeg")
    live = seed(catalog, kind="image", preview_url="/api/generated-assets/live.jpeg")

    works = {item["assetId"]: item for item in client.get("/gallery/works").json()["works"]}
    assert list(works) == [live]
    assert works[live]["previewUrl"] == f"/gallery/works/{live}/media/preview"


def test_legacy_localhost_url_with_a_live_file_is_still_hidden(env) -> None:
    catalog, _, client = env
    legacy = seed(catalog, kind="image", preview_url="http://127.0.0.1:8000/generated-assets/live.jpeg")

    # A legacy dev host can never reach a visitor's browser; it is not a
    # displayable work even when the file happens to still exist on the server.
    assert client.get("/gallery/works").json()["total"] == 0
    assert client.get(f"/gallery/works/{legacy}/media/preview").status_code == 404


def test_static_imported_and_sample_urls_pass_through_untouched(env) -> None:
    catalog, _, client = env
    game = seed(catalog, kind="webpage", preview_url="/imported/demo/index.html")
    video = seed(catalog, kind="video", preview_url="/samples/demo.mp4")

    works = {item["assetId"]: item for item in client.get("/gallery/works").json()["works"]}
    assert works[game]["playUrl"] == "/imported/demo/index.html"
    assert works[video]["previewUrl"] == "/samples/demo.mp4"


def test_content_endpoint_returns_html_for_inline_games(env) -> None:
    catalog, _, client = env
    live = seed(catalog, kind="webpage", content="<html><body>play me</body></html>")

    response = client.get(f"/gallery/works/{live}/content")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "play me" in response.text
    assert response.headers["cache-control"] == "no-store"


def test_content_and_media_endpoints_reject_unpublished_or_other_kinds(env) -> None:
    catalog, _, client = env
    image = seed(catalog, kind="image", preview_url="/api/generated-assets/live.jpeg")
    hidden = seed(catalog, kind="webpage", content="<h1>hidden</h1>", published=False)

    assert client.get(f"/gallery/works/{image}/content").status_code == 404
    assert client.get(f"/gallery/works/{hidden}/content").status_code == 404
    assert client.get(f"/gallery/works/{image}/media/preview").status_code == 200
    assert client.get(f"/gallery/works/{image}/media/cover").status_code == 404
    assert client.get(f"/gallery/works/{image}/media/other").status_code == 404
    assert client.get(f"/gallery/works/{hidden}/media/preview").status_code == 404


def test_unpublishing_a_work_removes_it_immediately(env) -> None:
    catalog, _, client = env
    live = seed(catalog, kind="webpage", content="<h1>game</h1>")
    assert client.get(f"/gallery/works/{live}").status_code == 200

    unpublish(catalog, live)

    assert client.get(f"/gallery/works/{live}").status_code == 404
    assert client.get("/gallery/works").json()["total"] == 0


def test_gallery_responses_are_frameable_but_other_routes_stay_denied() -> None:
    """Inline games need a same-origin iframe; every other API must stay DENY."""
    from apps.api.app.main import create_app

    client = TestClient(create_app())
    assert client.get("/gallery/works").headers["x-frame-options"] == "SAMEORIGIN"
    assert client.get("/health").headers["x-frame-options"] == "DENY"


def test_kind_filter_and_no_write_routes(env) -> None:
    catalog, _, client = env
    seed(catalog, kind="webpage", content="<h1>game</h1>")
    seed(catalog, kind="image", preview_url="/samples/pic.png")

    assert client.get("/gallery/works?kind=image").json()["total"] == 1
    for method in ("post", "put", "patch", "delete"):
        assert getattr(client, method)("/gallery/works").status_code in (404, 405)
