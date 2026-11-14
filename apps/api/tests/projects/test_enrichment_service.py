"""富化子系统：任务账本 + 编排服务的关键规则。

每个用例都真的调函数、真的读写 SQLite、真的落盘 WebP，不做字符串匹配。
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import sqlite3

import pytest

from apps.api.app.media.cover_generator import NO_MODEL_MESSAGE
from apps.api.app.media.gateway import MediaGenerationResult
from apps.api.app.media.storage import GeneratedAssetStore
from apps.api.app.models.registry import ModelCapability
from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.enrichment.jobs import (
    FAILED,
    QUEUED,
    RUNNING,
    SUCCEEDED,
    EnrichmentJobStore,
    retry_delay_seconds,
)
from apps.api.app.projects.enrichment import prompts
from apps.api.app.projects.enrichment.service import (
    DailyLimitError,
    EnrichmentService,
    EnrichmentUnavailable,
    LockedError,
    NoModelError,
    PerAssetLimitError,
)


def make_png(width: int = 640, height: int = 480) -> bytes:
    Image = pytest.importorskip("PIL.Image")
    buffer = BytesIO()
    Image.new("RGB", (width, height), (120, 200, 160)).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeProvider:
    provider_id = "provider-image"
    provider_kind = "custom"
    model_id = "fake-image"


class FakeRegistry:
    """只实现 ``resolve_candidates``，够富化服务用。"""

    def __init__(self, *, image: int = 1, text: int = 1) -> None:
        self._image = image
        self._text = text

    def resolve_candidates(self, organization_id: str, capability: ModelCapability, *, allow_foreign: bool = False):
        if capability == ModelCapability.IMAGE:
            return [FakeProvider() for _ in range(self._image)]
        if capability == ModelCapability.TEXT:
            return [FakeProvider() for _ in range(self._text)]
        return []


class FakeMediaGateway:
    """不联网的供应商替身：成功时回一个真实 PNG 的 data URI。"""

    def __init__(self, *, error: Exception | None = None) -> None:
        self._error = error
        self.calls: list[str] = []

    def submit(self, provider, job):
        self.calls.append(job.prompt)
        if self._error is not None:
            raise self._error
        return MediaGenerationResult(state="succeeded", preview_url="data:image/png;base64," + __import__("base64").b64encode(make_png()).decode())


class RecordingAudit:
    """只记 action 的审计替身：用来断言 force 成功记的是「重生成」而不是「生成」。"""

    def __init__(self) -> None:
        self.actions: list[str] = []

    def record(self, **kwargs) -> None:
        self.actions.append(str(kwargs.get("action") or ""))


class FakeTextGateway:
    def __init__(self, content: str) -> None:
        self._content = content
        self.instructions: list[str] = []

    def generate_text(self, organization_id: str, prompt: str, **kwargs):
        self.instructions.append(prompt)
        return _text_result(self._content)


def _text_result(content: str):
    """``generate_text`` 的返回值只需要一个 ``content`` 字段。"""

    class _Result:
        pass

    result = _Result()
    result.content = content
    return result


class RoutingTextGateway:
    """按指令分流：起标题回 ``title``，写简介回 ``summary``。

    简介任务现在会在末尾顺手救一次兜底标题，同一个 gateway 要能分开回答两种指令，
    否则「标题不合格」和「简介不合格」会混在一起，测不出真正的原因。
    """

    TITLE_MARKER = "起一个中文标题"

    def __init__(self, *, title: str = "", summary: str = "", title_error: Exception | None = None) -> None:
        self.title = title
        self.summary = summary
        self.title_error = title_error
        self.instructions: list[str] = []

    @property
    def title_instructions(self) -> list[str]:
        return [prompt for prompt in self.instructions if self.TITLE_MARKER in prompt]

    def generate_text(self, organization_id: str, prompt: str, **kwargs):
        self.instructions.append(prompt)
        if self.TITLE_MARKER in prompt:
            if self.title_error is not None:
                raise self.title_error
            return _text_result(self.title)
        return _text_result(self.summary)


@pytest.fixture
def catalog(tmp_path: Path) -> CreativeAssetCatalog:
    return CreativeAssetCatalog(tmp_path / "platform.db")


@pytest.fixture
def jobs(tmp_path: Path) -> EnrichmentJobStore:
    return EnrichmentJobStore(tmp_path / "platform.db")


def seed(catalog: CreativeAssetCatalog, *, kind: str = "webpage", **kwargs):
    defaults = dict(
        project_id="p-1", organization_id="org-001", owner_user_id="student-001",
        kind=kind, title="太阳系小网站", preview_url="", prompt="做一个太阳系网页",
    )
    defaults.update(kwargs)
    return catalog.create(**defaults)


# ---------------------------------------------------------------------------
# 任务账本
# ---------------------------------------------------------------------------


def test_enqueue_deduplicates_running_jobs(jobs: EnrichmentJobStore) -> None:
    first, deduplicated = jobs.enqueue("asset-1", "org-001", "cover")
    second, deduplicated_again = jobs.enqueue("asset-1", "org-001", "cover")

    assert deduplicated is False
    assert deduplicated_again is True
    assert second.job_id == first.job_id


def test_claim_moves_queued_to_running_once(jobs: EnrichmentJobStore) -> None:
    jobs.enqueue("asset-1", "org-001", "cover")

    claimed = jobs.claim_next()
    assert claimed is not None and claimed.state == RUNNING and claimed.attempts == 1
    # 同一条任务不会被认领两次
    assert jobs.claim_next() is None


def test_failed_job_with_retry_at_returns_to_queue(jobs: EnrichmentJobStore) -> None:
    job, _ = jobs.enqueue("asset-1", "org-001", "cover")
    jobs.claim_next()
    jobs.mark_failed(job.job_id, "供应商超时", retry_at="2999-01-01T00:00:00+00:00")

    stored = jobs.get(job.job_id)
    assert stored.state == QUEUED
    assert stored.error == "供应商超时"
    # 未到重试时间不会被认领
    assert jobs.claim_next() is None


def test_terminal_failure_is_not_retried(jobs: EnrichmentJobStore) -> None:
    job, _ = jobs.enqueue("asset-1", "org-001", "cover")
    jobs.claim_next()
    jobs.mark_failed(job.job_id, NO_MODEL_MESSAGE)

    stored = jobs.get(job.job_id)
    assert stored.state == FAILED
    assert stored.error == NO_MODEL_MESSAGE


def test_retry_backoff_is_exponential_and_capped() -> None:
    assert [retry_delay_seconds(n) for n in (1, 2, 3)] == [1, 2, 4]
    assert retry_delay_seconds(20) == 300


def test_counters_and_stats(jobs: EnrichmentJobStore) -> None:
    first, _ = jobs.enqueue("asset-1", "org-001", "cover")
    jobs.enqueue("asset-2", "org-001", "summary")
    jobs.claim_next()
    jobs.mark_succeeded(first.job_id)

    assert jobs.count_today("cover") == 1
    assert jobs.count_for_asset("asset-1", "cover") == 1
    assert jobs.count_for_asset("asset-2", "cover") == 0
    stats = jobs.stats()
    assert stats["total"] == 2
    assert stats["failedJobs"] == 0
    assert jobs.list_jobs(state=QUEUED)[0].asset_id in {"asset-1", "asset-2"}


# ---------------------------------------------------------------------------
# 封面编排
# ---------------------------------------------------------------------------


def _service(catalog, jobs, *, registry=None, media_gateway=None, text_gateway=None, audit_log=None) -> EnrichmentService:
    return EnrichmentService(
        catalog, jobs,
        providers=registry if registry is not None else FakeRegistry(),
        model_gateway=text_gateway,
        media_gateway=media_gateway if media_gateway is not None else FakeMediaGateway(),
        audit_log=audit_log,
    )


def test_ai_cover_is_written_as_a_relative_url_and_a_real_webp(catalog, jobs, tmp_path) -> None:
    asset = seed(catalog)
    service = _service(catalog, jobs)
    service.enqueue(asset, "cover")

    job = jobs.claim_next()
    service.process(job)

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.cover_source == "ai"
    assert updated.cover_url.startswith("/generated-assets/cover-")
    assert updated.cover_url.endswith(".webp")
    # 相对路径是硬约束：绝对 URL 会被展厅的 LEGACY_HOSTS 判空丢弃。
    assert "://" not in updated.cover_url
    written = Path(tmp_path / "generated-assets") / updated.cover_url.rsplit("/", 1)[-1]
    assert written.is_file() and written.stat().st_size > 0
    assert jobs.get(job.job_id).state == SUCCEEDED


def test_locked_cover_is_never_overwritten(catalog, jobs) -> None:
    asset = seed(catalog, cover_locked=True, cover_url="/manual.png", cover_source="manual")
    service = _service(catalog, jobs)
    job, _ = jobs.enqueue(asset.asset_id, "org-001", "cover")
    jobs.claim_next()

    service.process(jobs.get(job.job_id))

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.cover_url == "/manual.png"
    assert updated.cover_source == "manual"
    assert jobs.get(job.job_id).state == SUCCEEDED


def test_locked_cover_rejects_enqueue_unless_forced(catalog, jobs) -> None:
    asset = seed(catalog, cover_locked=True)
    service = _service(catalog, jobs)

    with pytest.raises(LockedError):
        service.enqueue(asset, "cover")
    outcome = service.enqueue(asset, "cover", force=True)
    assert outcome.state == QUEUED


def test_forced_cover_job_actually_overwrites_a_locked_cover(catalog, jobs) -> None:
    """P1 回归点：force 入队后 worker 必须真的重新出图，不能静默 succeeded。"""
    audit = RecordingAudit()
    asset = seed(catalog, cover_locked=True, cover_url="/manual.png", cover_source="manual")
    service = EnrichmentService(catalog, jobs, providers=FakeRegistry(), media_gateway=FakeMediaGateway(), audit_log=audit)

    outcome = service.enqueue(asset, "cover", force=True)
    assert jobs.get(outcome.job_id).force is True
    jobs.claim_next()

    service.process(jobs.get(outcome.job_id))

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.cover_url.startswith("/generated-assets/cover-"), "封面必须真的被换掉"
    assert updated.cover_source == "ai"
    # 一次强制重生成不能让锁失效
    assert updated.cover_locked is True
    assert "work.cover_regenerated" in audit.actions
    assert "work.cover_generated" not in audit.actions


def test_forced_summary_job_actually_overwrites_a_locked_summary(catalog, jobs) -> None:
    good = "孩子们把水的三态变化做成了可以点的动画，每一页都能看到水滴变成水蒸气再落回地面。"
    audit = RecordingAudit()
    asset = seed(catalog, summary="老师写的介绍。", summary_locked=True, summary_source="manual")
    service = EnrichmentService(catalog, jobs, providers=FakeRegistry(), model_gateway=FakeTextGateway(good), audit_log=audit)

    outcome = service.enqueue(asset, "summary", force=True)
    assert jobs.get(outcome.job_id).force is True
    jobs.claim_next()

    service.process(jobs.get(outcome.job_id))

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.summary == good
    assert updated.summary_source == "ai"
    assert updated.summary_locked is True
    assert "work.summary_regenerated" in audit.actions


def test_force_enqueue_is_not_swallowed_by_a_pending_plain_job(jobs) -> None:
    """条排队中的非 force 任务越不过锁，force 请求不能去重命中它。"""
    plain, _ = jobs.enqueue("asset-1", "org-001", "cover")
    forced, deduplicated = jobs.enqueue("asset-1", "org-001", "cover", force=True)

    assert deduplicated is False
    assert forced.job_id != plain.job_id
    assert forced.force is True and plain.force is False
    again, deduplicated_again = jobs.enqueue("asset-1", "org-001", "cover", force=True)
    assert deduplicated_again is True and again.job_id == forced.job_id


def test_old_ledger_table_is_healed_with_the_force_column(tmp_path: Path) -> None:
    """上线前的库没有 ``force`` 列，自愈式 ALTER 必须补齐且老行按 False 读。"""
    db_path = tmp_path / "legacy.db"
    connection = sqlite3.connect(db_path)
    connection.execute(
        """create table asset_enrichment_jobs (
            job_id text primary key, asset_id text not null, organization_id text not null,
            kind text not null, state text not null, attempts integer not null default 0,
            next_attempt_at text not null default '', error text not null default '',
            created_at text not null, updated_at text not null
        )"""
    )
    connection.execute(
        "insert into asset_enrichment_jobs values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("enrich-legacy", "asset-old", "org-001", "cover", "succeeded", 1, "", "", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
    )
    connection.commit()
    connection.close()

    store = EnrichmentJobStore(db_path)

    assert store.get("enrich-legacy").force is False
    job, _ = store.enqueue("asset-new", "org-001", "cover", force=True)
    assert store.get(job.job_id).force is True


def test_no_model_on_upload_is_recorded_instead_of_silently_skipped(catalog, jobs) -> None:
    """P2：没有模型时上传不排任务，但必须留下「为什么没有封面」的痕迹。"""
    audit = RecordingAudit()
    service = EnrichmentService(catalog, jobs, providers=FakeRegistry(image=0, text=0), media_gateway=FakeMediaGateway(), audit_log=audit)
    asset = seed(catalog)

    assert service.enqueue_quietly(asset, "cover") is None
    assert service.enqueue_quietly(asset, "summary") is None

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.cover_error == "没有可用的图像生成模型"
    assert audit.actions.count("work.enrichment_blocked") == 2
    # 一条任务都没排，队列是干净的
    assert jobs.stats()["total"] == 0


def test_origin_preview_image_is_reused_and_compressed(catalog, jobs, tmp_path) -> None:
    preview = tmp_path / "generated-assets" / "job-001.png"
    preview.parent.mkdir(parents=True, exist_ok=True)
    preview.write_bytes(make_png(1600, 900))
    asset = seed(catalog, kind="image", preview_url="/generated-assets/job-001.png")
    service = _service(catalog, jobs, media_gateway=FakeMediaGateway())

    service.enqueue(asset, "cover", force=True)
    service.process(jobs.claim_next())

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.cover_source == "origin"
    assert updated.cover_url.endswith(".webp")


def test_embedded_document_image_is_used_for_document_works(catalog, jobs, tmp_path) -> None:
    from apps.api.tests.projects.test_documents import make_image, make_pptx  # 复用真实构造器
    from apps.api.app.projects.artifact_storage import WorkArtifactStore

    uploads = WorkArtifactStore(tmp_path / "work-artifacts")
    asset = seed(catalog, kind="document", title="水的循环", origin="teacher_upload")
    uploads.save(asset.asset_id, "org-001", "水的循环.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                 make_pptx([["水的循环"]], {"ppt/media/image1.png": make_image(800, 600)}))
    service = EnrichmentService(catalog, jobs, providers=FakeRegistry(), media_gateway=FakeMediaGateway(), uploads=uploads)

    service.enqueue(asset, "cover", force=True)
    service.process(jobs.claim_next())

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.cover_source == "doc_embed"
    assert updated.cover_url.endswith(".webp")


def test_video_works_do_not_get_a_generated_cover(catalog, jobs) -> None:
    asset = seed(catalog, kind="video", preview_url="/samples/demo.mp4")
    service = _service(catalog, jobs)

    service.enqueue(asset, "cover", force=True)
    service.process(jobs.claim_next())

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.cover_url == ""
    assert updated.cover_source == "none"


def test_failure_only_writes_cover_error_and_never_touches_review_state(catalog, jobs) -> None:
    asset = seed(catalog)
    catalog._review(asset.asset_id, "org-001", "approved", False)
    service = _service(catalog, jobs, media_gateway=FakeMediaGateway(error=RuntimeError("供应商 500")))

    service.enqueue(asset, "cover")
    job = jobs.claim_next()
    service.process(job)

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.cover_error == "供应商 500"
    assert updated.cover_url == ""
    # 审核态 / 创作态 / 可见性一个字都没动
    assert updated.review_state == "approved"
    assert updated.work_state == "submitted"
    assert updated.visibility == "organization"
    # 第一次失败仍然可重试
    assert jobs.get(job.job_id).state == QUEUED


def test_failure_after_three_attempts_becomes_terminal(catalog, jobs) -> None:
    asset = seed(catalog)
    service = _service(catalog, jobs, media_gateway=FakeMediaGateway(error=RuntimeError("一直失败")))
    service.enqueue(asset, "cover", force=True)
    job = jobs.claim_next()
    job = type(job)(**{**job.__dict__, "attempts": 3})

    service.process(job)

    assert jobs.get(job.job_id).state == FAILED


def test_no_image_model_fails_once_without_retry(catalog, jobs) -> None:
    asset = seed(catalog)
    service = _service(catalog, jobs, registry=FakeRegistry(image=0))

    with pytest.raises(NoModelError):
        service.enqueue(asset, "cover")

    # worker 路径（不经过 enqueue 的模型预检）也要一次判死
    job, _ = jobs.enqueue(asset.asset_id, "org-001", "cover")
    claimed = jobs.claim_next()
    service.process(claimed)

    stored = jobs.get(job.job_id)
    assert stored.state == FAILED
    assert stored.error == NO_MODEL_MESSAGE
    assert catalog.get(asset.asset_id, "org-001").cover_error == NO_MODEL_MESSAGE


def test_daily_limit_rejects_enqueue(catalog, jobs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COVER_AI_DAILY_LIMIT", "1")
    service = _service(catalog, jobs)
    first = seed(catalog, project_id="p-1")
    second = seed(catalog, project_id="p-2")

    service.enqueue(first, "cover")
    jobs.claim_next()  # 让第一条进入 running，计入今日调用

    with pytest.raises(DailyLimitError):
        service.enqueue(second, "cover")


def test_per_asset_limit_blocks_the_fourth_call(catalog, jobs) -> None:
    asset = seed(catalog)
    service = _service(catalog, jobs)
    for index in range(3):
        job, _ = jobs.enqueue(asset.asset_id, "org-001", "cover")
        jobs.claim_next()
        jobs.mark_failed(job.job_id, f"第{index}次失败")  # 终态失败，不回到队列

    with pytest.raises(PerAssetLimitError):
        service.enqueue(asset, "cover")
    # force 可以越
    assert service.enqueue(asset, "cover", force=True).state == QUEUED


# ---------------------------------------------------------------------------
# 简介编排
# ---------------------------------------------------------------------------


def test_summary_from_model_is_stored_with_source_ai(catalog, jobs) -> None:
    asset = seed(catalog)
    good = "孩子们做了一个可以拖动星球的小网页，点一下星球能看到它的名字和一圈光环。最亮眼的是右上角那颗会自己转的太阳。"
    service = _service(catalog, jobs, text_gateway=FakeTextGateway(good))

    service.enqueue(asset, "summary")
    service.process(jobs.claim_next())

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.summary == good
    assert updated.summary_source == "ai"


@pytest.mark.parametrize(
    "bad",
    [
        "本作品通过三维模型展现了太阳系的宏大，旨在激发学生对天文的兴趣。",
        "这是一个由 AI 生成的太阳系网页，点击即可观看。",
        "我做的太阳系网页，快来玩呀😀。",
    ],
)
def test_bad_summary_falls_back_to_template(catalog, jobs, bad: str) -> None:
    asset = seed(catalog)
    service = _service(catalog, jobs, text_gateway=FakeTextGateway(bad))

    service.enqueue(asset, "summary")
    service.process(jobs.claim_next())

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.summary_source == "template"
    assert updated.summary.startswith("这是一件")
    # 兜底句自带品类动作，不能是「…是它最想让人看到的地方」这种万能句
    assert "点开就能玩" in updated.summary
    assert prompts.summary_violations(updated.summary) == []


def test_locked_summary_is_never_overwritten(catalog, jobs) -> None:
    asset = seed(catalog, summary="老师已经写好的介绍。", summary_locked=True, summary_source="manual")
    service = _service(catalog, jobs, text_gateway=FakeTextGateway("完全不同的一段介绍文字，长度也够长。"))
    job, _ = jobs.enqueue(asset.asset_id, "org-001", "summary")
    jobs.claim_next()

    service.process(jobs.get(job.job_id))

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.summary == "老师已经写好的介绍。"
    assert updated.summary_source == "manual"


def test_no_text_model_raises_unavailable(catalog, jobs) -> None:
    asset = seed(catalog)
    service = _service(catalog, jobs, registry=FakeRegistry(text=0), text_gateway=FakeTextGateway("x"))
    job, _ = jobs.enqueue(asset.asset_id, "org-001", "summary")
    jobs.claim_next()

    with pytest.raises(EnrichmentUnavailable):
        service._process_summary(jobs.get(job.job_id), asset)


# ---------------------------------------------------------------------------
# 网页正文：asset.content 压成摘要进提示词
# ---------------------------------------------------------------------------

#: 线上网页作品的真实形态：一堆 CSS / JS，正文只有一两句，带画布和按钮。
SUBMARINE_HTML = """<html><head><style>body{margin:0}</style><script>var n=0; requestAnimationFrame(loop);</script></head>
<body><h1>海底世界</h1><p>点一下海里的动物会发出不同的声音，画面上有鱼群和珊瑚。</p>
<canvas id="c"></canvas><button onclick="dive()">下潜</button></body></html>"""

#: 顺着正文写的简介：里面「音效」的出处是正文那句「不同的声音」。
SUBMARINE_SUMMARY = "页面把海底世界做成了可以点的场景，点一下海里的动物会发出不同的声音，画面里有鱼群和珊瑚，操作时还带着轻柔的音效。"


def test_webpage_content_is_compressed_into_the_summary_instruction(catalog, jobs) -> None:
    """网页作品从来不传提纲，正文必须自己进提示词，否则模型只有一行「继续完成。」。"""
    asset = seed(catalog, kind="webpage", title="海底世界网页", prompt="继续完成。", content=SUBMARINE_HTML)
    gateway = FakeTextGateway(SUBMARINE_SUMMARY)
    service = _service(catalog, jobs, text_gateway=gateway)

    service.enqueue(asset, "summary")
    service.process(jobs.claim_next())

    instruction = gateway.instructions[0]
    assert "页面实际内容（仅供理解，不要照抄）：" in instruction
    assert "点一下海里的动物会发出不同的声音" in instruction
    # CSS / JS 一个字都不许进提示词
    assert "margin:0" not in instruction
    assert "requestAnimationFrame" not in instruction
    # 「页面组成」只在真检测到时才有
    assert "画面用画布绘制" in instruction
    assert "有可点击的按钮" in instruction
    # 有正文就是材料充足，不再降到薄材料的 60–90 字
    assert "80–120 字" in instruction
    assert "60–90 字" not in instruction
    # 摘要本身算出处：正文写着「不同的声音」，简介写「音效」不该被判编造而降级成模板句
    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.summary == SUBMARINE_SUMMARY
    assert updated.summary_source == "ai"


def test_webpage_without_content_falls_back_to_the_thin_material_branch(catalog, jobs) -> None:
    """线上 17 件正文为空的网页作品：行为必须与改动前完全一致。"""
    asset = seed(catalog, kind="webpage", title="继续完成。", prompt="", content="")
    gateway = FakeTextGateway(SUBMARINE_SUMMARY)
    service = _service(catalog, jobs, text_gateway=gateway)

    service.enqueue(asset, "summary")
    service.process(jobs.claim_next())

    instruction = gateway.instructions[0]
    assert "页面实际内容" not in instruction
    assert "60–90 字" in instruction


@pytest.mark.parametrize("kind", ["document", "image", "video", "music", "text"])
def test_other_kinds_never_get_a_page_digest(catalog, jobs, kind: str) -> None:
    """课件已有提纲，其余 kind 没有 HTML 正文：一律传空串，提示词保持原样。"""
    asset = seed(catalog, kind=kind, title="海底世界", prompt="做一个海底世界", content=SUBMARINE_HTML)
    gateway = FakeTextGateway(SUBMARINE_SUMMARY)
    service = _service(catalog, jobs, text_gateway=gateway)

    service.enqueue(asset, "summary")
    service.process(jobs.claim_next())

    assert "页面实际内容" not in gateway.instructions[0]


def test_huge_webpage_content_is_capped_before_it_reaches_the_prompt(catalog, jobs) -> None:
    """线上最大 58MB：长度守卫必须在压正文之前生效，且尾部内容不进提示词。"""
    big = "<p>" + "甲" * (prompts.PAGE_DIGEST_INPUT_MAX_CHARS + 1024) + "</p><p>尾部标记文字不该进材料</p>"
    asset = seed(catalog, kind="webpage", title="海底世界网页", prompt="继续完成。", content=big)
    gateway = FakeTextGateway(SUBMARINE_SUMMARY)
    service = _service(catalog, jobs, text_gateway=gateway)

    service.enqueue(asset, "summary")
    service.process(jobs.claim_next())

    instruction = gateway.instructions[0]
    assert "页面实际内容" in instruction
    assert "尾部标记文字" not in instruction
    # 提示词总长度仍然可控（摘要上限 400 字 + 固定要求）
    assert len(instruction) < 2000


# ---------------------------------------------------------------------------
# AI 标题：把兜底命名救回来
# ---------------------------------------------------------------------------

GOOD_SUMMARY = "孩子们把水的三态变化做成了可以点的动画，每一页都能看到水滴变成水蒸气再落回地面。"


def test_fallback_title_is_replaced_by_a_valid_ai_title(catalog, jobs) -> None:
    """兜底标题（「未命名网页作品」）必须能被 AI 换掉，且简介照常写入。"""
    audit = RecordingAudit()
    asset = seed(catalog, title="未命名网页作品", title_source="fallback")
    gateway = RoutingTextGateway(title="会发光的魔法书首页", summary=GOOD_SUMMARY)
    service = _service(catalog, jobs, text_gateway=gateway, audit_log=audit)

    service.enqueue(asset, "summary")
    job = jobs.claim_next()
    service.process(job)

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.title == "会发光的魔法书首页"
    assert updated.title_source == "ai"
    # 简介不受影响，任务也是成功的
    assert updated.summary == GOOD_SUMMARY and updated.summary_source == "ai"
    assert jobs.get(job.job_id).state == SUCCEEDED
    assert "work.title_generated" in audit.actions
    # 指令里必须带上品类词与「禁止照抄」的要求
    instruction = gateway.title_instructions[0]
    assert "网页作品" in instruction
    assert "禁止照抄原句" in instruction


@pytest.mark.parametrize(
    "bad_title",
    [
        "《会发光的魔法书》",  # 书名号
        "继续完成",  # 就是被误当成标题的那句需求
        "魔法书首页_v2",  # 版本号残留
        "太阳",  # 只有两个字：太短，不像标题
        "会发光的魔法书首页😀",  # emoji
        "第一版",  # 版本词
    ],
)
def test_invalid_ai_title_keeps_the_original(catalog, jobs, bad_title: str) -> None:
    """候选标题不合格时保持原值，绝不把第二个坏标题写进库里。"""
    asset = seed(catalog, title="未命名网页作品", title_source="fallback")
    gateway = RoutingTextGateway(title=bad_title, summary=GOOD_SUMMARY)
    service = _service(catalog, jobs, text_gateway=gateway)

    service.enqueue(asset, "summary")
    job = jobs.claim_next()
    service.process(job)

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.title == "未命名网页作品"
    assert updated.title_source == "fallback"
    # 简介仍然写成，任务仍然成功
    assert updated.summary == GOOD_SUMMARY
    assert jobs.get(job.job_id).state == SUCCEEDED


def test_model_failure_on_the_title_never_fails_the_summary_job(catalog, jobs) -> None:
    """起标题崩了只允许留日志：简介任务的成败不能被它拖下水。"""
    asset = seed(catalog, title="未命名网页作品", title_source="fallback")
    gateway = RoutingTextGateway(title="", summary=GOOD_SUMMARY, title_error=RuntimeError("供应商 500"))
    service = _service(catalog, jobs, text_gateway=gateway)

    service.enqueue(asset, "summary")
    job = jobs.claim_next()
    service.process(job)

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.title == "未命名网页作品" and updated.title_source == "fallback"
    assert updated.summary == GOOD_SUMMARY
    assert jobs.get(job.job_id).state == SUCCEEDED


@pytest.mark.parametrize("title_source", ["manual", "filename_clean", "ai"])
def test_only_fallback_titles_are_rewritten(catalog, jobs, title_source: str) -> None:
    """老师起的、文件名清洗出来的、已经由 AI 起过的标题，一个字都不许动。"""
    asset = seed(catalog, title="海底世界探秘", title_source=title_source)
    gateway = RoutingTextGateway(title="另一个完全不同标题", summary=GOOD_SUMMARY)
    service = _service(catalog, jobs, text_gateway=gateway)

    service.enqueue(asset, "summary")
    service.process(jobs.claim_next())

    updated = catalog.get(asset.asset_id, "org-001")
    assert updated.title == "海底世界探秘"
    assert updated.title_source == title_source
    assert gateway.title_instructions == []


# ---------------------------------------------------------------------------
# 统计
# ---------------------------------------------------------------------------


def test_stats_counts_missing_cover_and_summary(catalog, jobs) -> None:
    with_cover = seed(catalog, project_id="p-1", cover_url="/generated-assets/cover-a.webp", cover_source="ai", summary="有简介")
    seed(catalog, project_id="p-2")
    service = _service(catalog, jobs)

    stats = service.stats("org-001")

    assert stats["total"] == 2
    assert stats["withCover"] == 1
    assert stats["missingCover"] == 1
    assert stats["coverBySource"]["ai"] == 1
    assert stats["coverBySource"]["none"] == 1
    assert stats["withSummary"] == 1
    assert stats["dailyLimit"] == 100
    assert catalog.get(with_cover.asset_id, "org-001").summary == "有简介"
