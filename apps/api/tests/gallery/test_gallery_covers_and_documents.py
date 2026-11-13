"""匿名展厅：两种封面来源都要能读到，课件要能预览。

回归的线上缺陷：老师**手动上传**的封面存的是 ``/works/{id}/media/cover``（需鉴权），
展厅原样返回这个 URL，匿名访客点开必然 401——手传封面在展厅里本来就是坏的。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.testclient import TestClient

from apps.api.app.gallery.routes import create_gallery_router
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.showcase_media import ShowcaseMediaStore


class FakeGeneratedFiles:
    """只实现展厅用得到的两个方法。"""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.suffixes = {".webp": "image/webp", ".jpeg": "image/jpeg", ".png": "image/png"}

    def resolve(self, filename: str) -> Path:
        if "/" in filename or "\\" in filename or ".." in filename:
            raise KeyError(filename)
        path = self.root / filename
        if not path.is_file() or path.suffix.lower() not in self.suffixes:
            raise KeyError(filename)
        return path

    def response(self, path: Path, *, public: bool = False) -> Response:
        return Response(path.read_bytes(), media_type=self.suffixes[path.suffix.lower()], headers={"Cache-Control": "no-store"})


@pytest.fixture
def env(tmp_path: Path):
    catalog = CreativeAssetCatalog(tmp_path / "platform.db")
    files = FakeGeneratedFiles(tmp_path / "generated-assets")
    showcase = ShowcaseMediaStore(tmp_path / "showcase-media")
    artifacts = WorkArtifactStore(tmp_path / "work-artifacts")
    app = FastAPI()
    app.include_router(create_gallery_router(catalog, files, showcase, artifacts))
    return catalog, files, showcase, artifacts, TestClient(app)


def seed(catalog: CreativeAssetCatalog, *, kind: str = "webpage", **overrides) -> str:
    defaults = dict(
        project_id="p-" + kind, organization_id="org-001", owner_user_id="student-1",
        kind=kind, title="示例作品", preview_url="", prompt="一只小火箭", content="",
    )
    defaults.update(overrides)
    asset = catalog.create(**defaults)
    catalog._review(asset.asset_id, "org-001", "approved", False)
    return asset.asset_id


def test_teacher_uploaded_cover_is_proxied_for_anonymous_visitors(env) -> None:
    catalog, _files, showcase, _artifacts, client = env
    asset_id = seed(catalog, kind="webpage", content="<h1>game</h1>")
    showcase.save(asset_id, "org-001", "cover", "封面.png", "image/png", b"hand-uploaded-cover")
    catalog.update_metadata(asset_id, "org-001", cover_url=f"/works/{asset_id}/media/cover", cover_source="manual")

    works = {item["assetId"]: item for item in client.get("/gallery/works").json()["works"]}
    assert works[asset_id]["coverUrl"] == f"/gallery/works/{asset_id}/media/cover"
    response = client.get(works[asset_id]["coverUrl"])
    assert response.status_code == 200
    assert response.content == b"hand-uploaded-cover"


def test_ai_generated_cover_is_also_proxied(env) -> None:
    catalog, files, _showcase, _artifacts, client = env
    (files.root / "cover-abc.webp").write_bytes(b"ai-cover")
    asset_id = seed(catalog, kind="webpage", content="<h1>game</h1>")
    catalog.update_metadata(asset_id, "org-001", cover_url="/generated-assets/cover-abc.webp", cover_source="ai")

    work = client.get(f"/gallery/works/{asset_id}").json()["work"]
    assert work["coverUrl"] == f"/gallery/works/{asset_id}/media/cover"
    assert work["coverSource"] == "ai"
    assert client.get(work["coverUrl"]).content == b"ai-cover"


def test_both_cover_sources_share_one_public_url_shape(env) -> None:
    catalog, files, showcase, _artifacts, client = env
    (files.root / "cover-xyz.webp").write_bytes(b"ai")
    ai_asset = seed(catalog, kind="webpage", content="<h1>a</h1>")
    catalog.update_metadata(ai_asset, "org-001", cover_url="/generated-assets/cover-xyz.webp", cover_source="ai")
    manual_asset = seed(catalog, kind="webpage", content="<h1>b</h1>")
    showcase.save(manual_asset, "org-001", "cover", "封面.png", "image/png", b"manual")
    catalog.update_metadata(manual_asset, "org-001", cover_url=f"/works/{manual_asset}/media/cover", cover_source="manual")

    works = {item["assetId"]: item for item in client.get("/gallery/works").json()["works"]}

    for asset_id in (ai_asset, manual_asset):
        assert works[asset_id]["coverUrl"] == f"/gallery/works/{asset_id}/media/cover"
        assert client.get(works[asset_id]["coverUrl"]).status_code == 200


def test_unpublished_work_media_is_not_proxied(env) -> None:
    catalog, _files, showcase, _artifacts, client = env
    asset = catalog.create(
        project_id="p-hidden", organization_id="org-001", owner_user_id="student-1",
        kind="webpage", title="草稿", preview_url="", prompt="", content="<h1>draft</h1>",
    )
    showcase.save(asset.asset_id, "org-001", "cover", "封面.png", "image/png", b"secret")
    catalog.update_metadata(asset.asset_id, "org-001", cover_url=f"/works/{asset.asset_id}/media/cover")

    assert client.get(f"/gallery/works/{asset.asset_id}/media/cover").status_code == 404


def test_dead_showcase_media_record_hides_the_cover_url(env) -> None:
    catalog, _files, _showcase, _artifacts, client = env
    asset_id = seed(catalog, kind="webpage", content="<h1>game</h1>")
    # 没有任何 showcase 记录，URL 指向一个不存在的媒体
    catalog.update_metadata(asset_id, "org-001", cover_url=f"/works/{asset_id}/media/cover")

    work = client.get(f"/gallery/works/{asset_id}").json()["work"]
    assert work["coverUrl"] == ""


def test_document_work_is_listed_even_without_a_cover(env) -> None:
    catalog, _files, _showcase, artifacts, client = env
    asset_id = seed(catalog, kind="document", title="水的循环", prompt="")
    artifacts.save(asset_id, "org-001", "水的循环.pdf", "application/pdf", b"%PDF-1.7\nwater cycle")

    body = client.get("/gallery/works").json()
    assert [item["assetId"] for item in body["works"]] == [asset_id]
    work = body["works"][0]
    assert work["kind"] == "document"
    assert work["playUrl"] == ""
    assert work["documentUrl"] == f"/gallery/works/{asset_id}/document"
    assert work["outlineUrl"] == f"/gallery/works/{asset_id}/document/outline"


def test_anonymous_document_and_outline_are_served(env) -> None:
    from apps.api.tests.projects.test_documents import make_pptx

    catalog, _files, _showcase, artifacts, client = env
    asset_id = seed(catalog, kind="document", title="太阳系")
    artifacts.save(
        asset_id, "org-001", "太阳系.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        make_pptx([["太阳系", "八颗行星"]]),
    )

    document = client.get(f"/gallery/works/{asset_id}/document")
    assert document.status_code == 200
    assert document.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert document.headers["content-disposition"] == "inline"

    outline = client.get(f"/gallery/works/{asset_id}/document/outline").json()
    assert outline["kind"] == "pptx"
    assert outline["slides"][0]["title"] == "太阳系"


def test_pdf_document_serves_pdf_media_type(env) -> None:
    catalog, _files, _showcase, artifacts, client = env
    asset_id = seed(catalog, kind="document", title="火山")
    artifacts.save(asset_id, "org-001", "火山.pdf", "application/pdf", b"%PDF-1.7\nvolcano")

    response = client.get(f"/gallery/works/{asset_id}/document")
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")


def test_document_endpoints_reject_non_document_and_unpublished(env) -> None:
    catalog, _files, _showcase, artifacts, client = env
    web = seed(catalog, kind="webpage", content="<h1>x</h1>")
    draft = catalog.create(
        project_id="p-draft", organization_id="org-001", owner_user_id="student-1",
        kind="document", title="草稿课件", preview_url="", prompt="",
    )
    artifacts.save(draft.asset_id, "org-001", "草稿.pdf", "application/pdf", b"%PDF-1.7\nx")

    assert client.get(f"/gallery/works/{web}/document").status_code == 404
    assert client.get(f"/gallery/works/{draft.asset_id}/document").status_code == 404
    assert client.get(f"/gallery/works/{draft.asset_id}/document/outline").status_code == 404


def test_gallery_payload_carries_summary(env) -> None:
    catalog, _files, _showcase, _artifacts, client = env
    asset_id = seed(catalog, kind="webpage", content="<h1>x</h1>")
    catalog.apply_enrichment(asset_id, "org-001", summary="一个可以拖动星球的小网页。", summary_source="ai")

    work = client.get(f"/gallery/works/{asset_id}").json()["work"]
    assert work["summary"] == "一个可以拖动星球的小网页。"
