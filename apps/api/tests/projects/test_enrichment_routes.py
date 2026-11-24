"""富化与文档相关的 HTTP 接口。

全部走真实的 ``create_app`` + ``TestClient``，断言真实的响应体与状态码。
"""

from __future__ import annotations

import os

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.classrooms.assistance import AssistanceManager
from apps.api.app.main import create_app
from apps.api.app.models.registry import ModelCapability, ModelProvider, ProviderRegistry, SecretVault
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.enrichment.jobs import EnrichmentJobStore
from apps.api.app.projects.enrichment.service import EnrichmentService
from apps.api.tests.projects.test_documents import make_image, make_pptx


class StaticTextGateway:
    """文字模型替身：固定回一段文案，够跑通 ``_process_summary``。"""

    def __init__(self, content: str) -> None:
        self._content = content

    def generate_text(self, organization_id: str, prompt: str, **kwargs):
        class _Result:
            pass

        result = _Result()
        result.content = self._content
        return result


def run_worker_round(*, providers=None, media_gateway=None, model_gateway=None) -> int:
    """真跑一遍 worker 的处理路径：认领 → ``_process_cover`` / ``_process_summary``。

    与 ``enrichment.worker.build_worker`` 用同一批环境变量（每个测试都被 conftest
    隔离到 tmp 目录），所以读写的正是接口写进去的那份库与产物目录。
    """
    storage_path = os.environ["PLATFORM_DB_PATH"]
    service = EnrichmentService(
        CreativeAssetCatalog(storage_path),
        EnrichmentJobStore(storage_path),
        providers=providers,
        model_gateway=model_gateway,
        media_gateway=media_gateway,
        uploads=WorkArtifactStore(os.environ["WORK_ARTIFACT_STORAGE_PATH"]),
    )
    processed = 0
    while service.process_once():
        processed += 1
        if processed > 20:  # pragma: no cover - 防御死循环
            break
    return processed


def classroom_manager() -> AssistanceManager:
    manager = AssistanceManager()
    manager.create("class-001", "org-001").teachers = {"teacher-001"}
    manager.open("class-001")
    return manager


def auth_service() -> AuthService:
    return AuthService(users={
        "teacher": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
        "admin": UserRecord("admin-001", "org-001", "organization_admin", hash_password("password")),
        "student": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
    })


def registry_with(*, image: bool = True, text: bool = False) -> ProviderRegistry:
    registry = ProviderRegistry(SecretVault(Fernet.generate_key()), storage_path=None)
    if image:
        registry.register(ModelProvider(
            provider_id="prov-image", organization_id="org-001", capability=ModelCapability.IMAGE,
            region="domestic", priority=1, api_key="sk-image", provider_kind="custom",
            model_id="img-1", base_url="https://api.example.test",
        ))
    if text:
        registry.register(ModelProvider(
            provider_id="prov-text", organization_id="org-001", capability=ModelCapability.TEXT,
            region="domestic", priority=1, api_key="sk-text", provider_kind="custom",
            model_id="text-1", base_url="https://api.example.test",
        ))
    return registry


def client_for(*, image: bool = True, text: bool = False) -> tuple[TestClient, dict[str, dict[str, str]]]:
    client = TestClient(create_app(auth_service=auth_service(), provider_registry=registry_with(image=image, text=text), assistance_manager=classroom_manager()))
    headers = {}
    for name in ("teacher", "admin", "student"):
        endpoint = "/auth/admin/login" if name == "admin" else "/auth/login"
        token = client.post(endpoint, json={"username": name, "password": "password"}).json()["accessToken"]
        headers[name] = {"Authorization": f"Bearer {token}"}
    return client, headers


def upload_document(client: TestClient, headers, *, filename: str = "03_水的循环-最终版.pptx", publish: bool = False):
    return client.post(
        "/works/upload", headers=headers["teacher"],
        data={"publishAsExample": "true" if publish else "false"},
        files={"file": (filename, make_pptx([["水的循环", "蒸发", "凝结"]], {"ppt/media/image1.png": make_image(800, 600)}), "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
    )


# ---------------------------------------------------------------------------
# 文档上传
# ---------------------------------------------------------------------------


def test_document_upload_infers_kind_normalizes_title_and_blanks_prompt() -> None:
    client, headers = client_for()

    response = upload_document(client, headers)

    assert response.status_code == 200
    work = response.json()
    assert work["kind"] == "document"
    assert work["uploadMode"] == "document"
    assert work["title"] == "水的循环"
    assert work["titleSource"] == "filename_clean"
    # 「教师上传作品」这种话不能再印在详情页上被家长当成孩子的原话
    assert work["prompt"] == ""
    assert work["origin"] == "teacher_upload"


def test_manual_title_wins_and_marks_title_source_manual() -> None:
    client, headers = client_for()

    response = client.post(
        "/works/upload", headers=headers["teacher"], data={"title": "我的课件"},
        files={"file": ("water.pptx", make_pptx([["x"]]), "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
    )

    assert response.json()["title"] == "我的课件"
    assert response.json()["titleSource"] == "manual"


def test_legacy_ppt_is_rejected_with_a_helpful_message() -> None:
    client, headers = client_for()

    response = client.post("/works/upload", headers=headers["teacher"], files={"file": ("老课件.ppt", b"\xd0\xcf\x11\xe0binary", "application/vnd.ms-powerpoint")})

    assert response.status_code == 422
    assert "docx" in response.json()["detail"]


def test_pdf_upload_is_a_document_work() -> None:
    client, headers = client_for()

    response = client.post("/works/upload", headers=headers["teacher"], files={"file": ("火山.pdf", b"%PDF-1.7\nvolcano", "application/pdf")})

    assert response.status_code == 200
    assert response.json()["kind"] == "document"
    # 「火山」只有两个字，按规则算「读不出标题」，走兜底命名：类型词 · 关键词
    assert response.json()["title"] == "课件 · 火山"
    assert response.json()["titleSource"] == "fallback"


def test_uploaded_document_is_visible_in_the_anonymous_gallery_with_an_outline() -> None:
    client, headers = client_for()
    work = upload_document(client, headers, publish=True).json()

    gallery = client.get("/gallery/works").json()
    item = next(entry for entry in gallery["works"] if entry["assetId"] == work["assetId"])
    assert item["kind"] == "document"
    assert item["documentUrl"] == f"/gallery/works/{work['assetId']}/document"

    outline = client.get(item["outlineUrl"]).json()
    assert outline["slides"][0]["title"] == "水的循环"
    assert outline["slides"][0]["bullets"][:2] == ["蒸发", "凝结"]

    document = client.get(item["documentUrl"])
    assert document.status_code == 200
    assert document.headers["content-disposition"] == "inline"


def test_document_and_outline_are_available_on_the_authenticated_route() -> None:
    client, headers = client_for()
    work = upload_document(client, headers).json()

    document = client.get(f"/works/{work['assetId']}/document", headers=headers["teacher"])
    outline = client.get(f"/works/{work['assetId']}/document/outline", headers=headers["teacher"])

    assert document.status_code == 200
    assert document.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert outline.json()["kind"] == "pptx"


def test_document_iframe_is_frameable_but_other_routes_stay_denied() -> None:
    client, headers = client_for()
    work = upload_document(client, headers).json()

    assert client.get(f"/works/{work['assetId']}/document", headers=headers["teacher"]).headers["x-frame-options"] == "SAMEORIGIN"
    assert client.get(f"/works/{work['assetId']}/document/outline", headers=headers["teacher"]).headers["x-frame-options"] == "SAMEORIGIN"
    assert client.get("/health").headers["x-frame-options"] == "DENY"


# ---------------------------------------------------------------------------
# 富化接口
# ---------------------------------------------------------------------------


def test_cover_enrichment_returns_503_when_no_image_model_exists() -> None:
    client, headers = client_for(image=False)
    work = upload_document(client, headers).json()

    response = client.post(f"/works/{work['assetId']}/enrichment/cover", headers=headers["teacher"], json={})

    assert response.status_code == 503
    assert "图像" in response.json()["detail"]


def test_force_cover_request_still_requires_a_model() -> None:
    client, headers = client_for(image=False)
    work = upload_document(client, headers).json()

    response = client.post(f"/works/{work['assetId']}/enrichment/cover", headers=headers["teacher"], json={"force": True})

    assert response.status_code == 503


def test_upload_response_carries_the_cover_error_after_enqueue() -> None:
    """无模型时上传不排任务，但响应体里的 coverError 必须已经是最新值。

    响应原先用的是入队**之前**的资产快照，所以库里对了、响应里还是空串。
    """
    client, headers = client_for(image=False, text=False)

    work = upload_document(client, headers).json()

    assert work["coverError"] == "没有可用的图像生成模型"
    assert client.get(f"/works/{work['assetId']}", headers=headers["teacher"]).json()["coverError"] == work["coverError"]


def test_upload_response_leaves_cover_error_empty_when_a_model_exists() -> None:
    client, headers = client_for(image=True, text=False)

    work = upload_document(client, headers).json()

    assert work["coverError"] == ""


def test_cover_enrichment_job_payload_shape() -> None:
    client, headers = client_for()
    work = upload_document(client, headers).json()

    response = client.post(f"/works/{work['assetId']}/enrichment/cover", headers=headers["teacher"], json={})
    body = response.json()

    assert response.status_code == 202
    assert body["jobId"].startswith("enrich-")
    assert body["state"] == "queued"
    # 上传时已自动入队同一条任务，所以这里应当是去重命中
    assert body["deduplicated"] is True
    assert body["coverState"] == {"source": "none", "locked": False, "error": ""}


def test_second_cover_request_is_deduplicated() -> None:
    client, headers = client_for()
    work = upload_document(client, headers).json()
    first = client.post(f"/works/{work['assetId']}/enrichment/cover", headers=headers["teacher"], json={}).json()

    second = client.post(f"/works/{work['assetId']}/enrichment/cover", headers=headers["teacher"], json={}).json()

    assert second["jobId"] == first["jobId"]
    assert second["deduplicated"] is True


def test_locked_cover_returns_409_then_a_forced_job_really_regenerates_it() -> None:
    """force 必须真的覆盖封面，而不是「202 queued → succeeded 但什么都没变」。

    这条用例之前只断言了 409 那一半就结束，force 之后完全没验，属假过。
    """
    client, headers = client_for(image=True, text=False)
    # 课件（内嵌大图 → doc_embed）不需要调供应商，也能把封面真的写进 cover_url。
    work = upload_document(client, headers).json()
    client.put(f"/works/{work['assetId']}/metadata", headers=headers["teacher"], json={"coverLocked": True})

    blocked = client.post(f"/works/{work['assetId']}/enrichment/cover", headers=headers["teacher"], json={})
    assert blocked.status_code == 409
    assert "锁定" in blocked.json()["detail"]

    forced = client.post(f"/works/{work['assetId']}/enrichment/cover", headers=headers["teacher"], json={"force": True})
    assert forced.status_code == 202
    # force 的意图必须落到任务记录上，否则 worker 处理时看不出来
    store = EnrichmentJobStore(os.environ["PLATFORM_DB_PATH"])
    assert store.get(forced.json()["jobId"]).force is True
    assert client.get(f"/works/{work['assetId']}", headers=headers["teacher"]).json()["coverUrl"] == ""

    # 真跑一遍 worker（认领 → _process_cover）
    assert run_worker_round(providers=registry_with()) >= 1

    updated = client.get(f"/works/{work['assetId']}", headers=headers["teacher"]).json()
    assert updated["coverUrl"] != "", "force 之后封面必须真的写进去"
    assert updated["coverSource"] != "none"
    # 一次强制重生成不能让锁永久失效
    assert updated["coverLocked"] is True


def test_locked_summary_returns_409_then_a_forced_job_really_rewrites_it() -> None:
    client, headers = client_for(image=True, text=True)
    work = upload_document(client, headers).json()
    client.put(f"/works/{work['assetId']}/metadata", headers=headers["teacher"], json={"summaryLocked": True})

    blocked = client.post(f"/works/{work['assetId']}/enrichment/summary", headers=headers["teacher"], json={})
    assert blocked.status_code == 409

    forced = client.post(f"/works/{work['assetId']}/enrichment/summary", headers=headers["teacher"], json={"force": True})
    assert forced.status_code == 202
    assert EnrichmentJobStore(os.environ["PLATFORM_DB_PATH"]).get(forced.json()["jobId"]).force is True

    regenerated = "课件从水的蒸发讲到降雨，中间配了示意图，最后留了三道思考题给同学课后动手验证。"
    assert run_worker_round(
        providers=registry_with(text=True),
        model_gateway=StaticTextGateway(regenerated),
    ) >= 1

    updated = client.get(f"/works/{work['assetId']}", headers=headers["teacher"]).json()
    assert updated["summary"] == regenerated
    assert updated["summarySource"] == "ai"
    assert updated["summaryLocked"] is True


def test_locked_summary_returns_409() -> None:
    client, headers = client_for(text=False)
    work = upload_document(client, headers).json()
    client.put(f"/works/{work['assetId']}/metadata", headers=headers["teacher"], json={"summaryLocked": True})

    blocked = client.post(f"/works/{work['assetId']}/enrichment/summary", headers=headers["teacher"], json={})

    assert blocked.status_code == 409
    assert "简介" in blocked.json()["detail"]


def test_summary_enrichment_returns_503_without_a_text_model() -> None:
    client, headers = client_for(text=False)
    work = upload_document(client, headers).json()

    response = client.post(f"/works/{work['assetId']}/enrichment/summary", headers=headers["teacher"], json={})

    assert response.status_code == 503


def test_daily_limit_returns_429(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COVER_AI_DAILY_LIMIT", "1")
    client, headers = client_for()
    first = upload_document(client, headers, filename="第一节.pptx").json()
    second = upload_document(client, headers, filename="第二节.pptx").json()
    # 消耗掉今天唯一的额度：直接操作账本，让一条任务进入「已尝试」状态
    store = EnrichmentJobStore(os.environ["PLATFORM_DB_PATH"])
    job, _ = store.enqueue("asset-consumed", "org-001", "cover")
    store.claim_next()
    store.mark_failed(job.job_id, "模拟失败")

    response = client.post(f"/works/{second['assetId']}/enrichment/cover", headers=headers["teacher"], json={})

    assert response.status_code == 429
    assert first["assetId"] != second["assetId"]


def test_enrichment_requires_staff_role() -> None:
    client, headers = client_for()
    work = upload_document(client, headers).json()

    response = client.post(f"/works/{work['assetId']}/enrichment/cover", headers=headers["student"], json={})

    assert response.status_code == 403


def test_enrichment_stats_shape() -> None:
    client, headers = client_for()
    upload_document(client, headers)

    stats = client.get("/works/enrichment/stats", headers=headers["teacher"]).json()

    assert stats["total"] == 1
    assert stats["missingCover"] == 1
    assert stats["dailyLimit"] == 100
    for key in ("withCover", "coverBySource", "withSummary", "missingSummary", "todayCoverCalls", "pendingJobs", "failedJobs", "lastError"):
        assert key in stats


def test_enrichment_jobs_listing() -> None:
    client, headers = client_for()
    work = upload_document(client, headers).json()

    jobs = client.get("/works/enrichment/jobs?kind=cover", headers=headers["teacher"]).json()

    assert any(job["assetId"] == work["assetId"] for job in jobs["jobs"])
    assert "queued" in jobs["states"]


# ---------------------------------------------------------------------------
# 标题提纯
# ---------------------------------------------------------------------------


def test_title_normalize_previews_then_applies() -> None:
    client, headers = client_for()
    response = client.post(
        "/works/upload", headers=headers["teacher"],
        files={"file": ("demo.html", b"<h1>demo</h1>", "text/html")},
    )
    asset_id = response.json()["assetId"]
    assert response.json()["titleSource"] == "fallback"

    preview = client.post(f"/works/{asset_id}/title/normalize", headers=headers["teacher"], json={"apply": False}).json()
    assert preview["applied"] is False
    assert preview["before"] == preview["after"]

    # 先把标题改成机器名，再提纯一次
    client.put(f"/works/{asset_id}/metadata", headers=headers["teacher"], json={"title": "太阳系小网站_v2_final(1)"})
    applied = client.post(f"/works/{asset_id}/title/normalize", headers=headers["teacher"], json={"apply": True}).json()

    assert applied["applied"] is True
    assert applied["after"] == "太阳系小网站"
    assert client.get(f"/works/{asset_id}", headers=headers["teacher"]).json()["title"] == "太阳系小网站"
    assert client.get(f"/works/{asset_id}", headers=headers["teacher"]).json()["titleSource"] == "filename_clean"


# ---------------------------------------------------------------------------
# 批量与元数据
# ---------------------------------------------------------------------------


def test_batch_title_dry_run_does_not_change_anything() -> None:
    client, headers = client_for()
    work = client.post("/works/upload", headers=headers["teacher"], files={"file": ("demo.html", b"<h1>x</h1>", "text/html")}).json()
    # 造一个「明显是文件名」的标题
    client.put(f"/works/{work['assetId']}/metadata", headers=headers["teacher"], json={"title": "太阳系小网站_v2_final(1)"})

    preview = client.post("/works/enrichment/batch", headers=headers["admin"], json={"mode": "title", "dryRun": True}).json()

    assert preview["dryRun"] is True
    assert preview["queued"] >= 1
    assert preview["items"][0]["after"] == "太阳系小网站"
    # dryRun 不改库
    assert client.get(f"/works/{work['assetId']}", headers=headers["teacher"]).json()["title"] == "太阳系小网站_v2_final(1)"


def test_batch_cover_only_targets_missing_covers() -> None:
    client, headers = client_for()
    first = upload_document(client, headers, filename="第一节.pptx").json()
    second = upload_document(client, headers, filename="第二节.pptx").json()
    client.put(f"/works/{first['assetId']}/metadata", headers=headers["teacher"], json={"coverUrl": "/generated-assets/cover-a.webp"})

    result = client.post("/works/enrichment/batch", headers=headers["admin"], json={"mode": "cover", "limit": 10}).json()

    touched = {item["assetId"] for item in result["items"]}
    assert second["assetId"] in touched
    assert first["assetId"] not in touched


def test_manual_summary_locks_itself() -> None:
    client, headers = client_for()
    work = upload_document(client, headers).json()

    updated = client.put(f"/works/{work['assetId']}/metadata", headers=headers["teacher"], json={"summary": "水受热变成水蒸气，升到天上遇冷又变回小水滴。"}).json()

    assert updated["summarySource"] == "manual"
    assert updated["summaryLocked"] is True
    assert updated["summary"].startswith("水受热")


def test_metadata_update_unlocks_explicitly() -> None:
    client, headers = client_for()
    work = upload_document(client, headers).json()
    client.put(f"/works/{work['assetId']}/metadata", headers=headers["teacher"], json={"summary": "老师写的介绍。"})

    updated = client.put(f"/works/{work['assetId']}/metadata", headers=headers["teacher"], json={"summaryLocked": False}).json()

    assert updated["summaryLocked"] is False
    assert updated["summary"] == "老师写的介绍。"


def test_asset_payload_exposes_enrichment_fields() -> None:
    client, headers = client_for()
    work = upload_document(client, headers).json()

    for key in ("summary", "summarySource", "coverSource", "coverPrompt", "coverLocked", "summaryLocked", "titleSource", "coverError", "coverMediaUrl"):
        assert key in work
    assert work["coverSource"] == "none"
    # 没有封面时不能给出取图地址：一旦给了，前端会停在第一级，图片本体、
    # 视频首帧、网页预览三级回退全部作废。这条断言原来写的是「无条件有值」，
    # 等于把 bug 固化成契约（见 _cover_media_url 的说明）。
    assert work["coverMediaUrl"] == ""
