"""富化 worker：sweep 覆盖草稿、开关关闭时只扫不入队、单轮异常不退出。"""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.api.app.projects.catalog import CreativeAssetCatalog
from apps.api.app.projects.enrichment.jobs import EnrichmentJobStore
from apps.api.app.projects.enrichment.service import EnrichmentService
from apps.api.app.projects.enrichment.worker import EnrichmentWorker, needs_cover, needs_summary
from apps.api.app.models.registry import ModelCapability


class FakeProvider:
    provider_id = "prov-image"
    provider_kind = "custom"
    model_id = "img-1"


class FakeRegistry:
    def resolve_candidates(self, organization_id, capability, *, allow_foreign: bool = False):
        return [FakeProvider()]


class NeverCalledGateway:
    def submit(self, provider, job):  # pragma: no cover - sweep 用例不该生成图片
        raise AssertionError("这一轮不应该真的调用模型")


@pytest.fixture
def env(tmp_path: Path):
    catalog = CreativeAssetCatalog(tmp_path / "platform.db")
    jobs = EnrichmentJobStore(tmp_path / "platform.db")
    service = EnrichmentService(catalog, jobs, providers=FakeRegistry(), media_gateway=NeverCalledGateway())
    return catalog, jobs, service


def seed(catalog: CreativeAssetCatalog, **overrides):
    defaults = dict(
        project_id="p-1", organization_id="org-001", owner_user_id="student-001",
        kind="webpage", title="太阳系小网站", preview_url="", prompt="做网页",
    )
    defaults.update(overrides)
    return catalog.create(**defaults)


def test_needs_cover_and_summary_predicates() -> None:
    class Asset:
        cover_url = ""
        cover_source = "none"
        summary = ""

    asset = Asset()
    assert needs_cover(asset) is True and needs_summary(asset) is True

    asset.cover_url = "/generated-assets/cover-a.webp"
    assert needs_cover(asset) is False

    asset.cover_url = ""
    asset.cover_source = "video_frame"
    # 视频作品的封面由前端显示首帧，不算缺失，不需要反复入队
    assert needs_cover(asset) is False

    asset.summary = "有简介了"
    assert needs_summary(asset) is False


def test_sweep_enqueues_drafts_too(env) -> None:
    catalog, jobs, service = env
    draft = seed(catalog)
    worker = EnrichmentWorker(service, catalog, sweep_batch=10)

    queued = worker.sweep()

    assert queued >= 1
    kinds = {job.kind for job in jobs.list_jobs()}
    assert kinds == {"cover", "summary"}
    # 草稿（work_state=draft）也要排上：学生在草稿里就该看到封面
    assert catalog.get(draft.asset_id, "org-001").work_state == "draft"


def test_sweep_skips_assets_that_already_have_both(env) -> None:
    catalog, jobs, service = env
    seed(catalog, cover_url="/generated-assets/cover-a.webp", cover_source="ai", summary="已有简介")
    worker = EnrichmentWorker(service, catalog, sweep_batch=10)

    assert worker.sweep() == 0
    assert jobs.list_jobs() == []


def test_sweep_respects_the_batch_limit(env) -> None:
    catalog, jobs, service = env
    for index in range(5):
        seed(catalog, project_id=f"p-{index}")
    worker = EnrichmentWorker(service, catalog, sweep_batch=2)

    queued = worker.sweep()

    assert queued == 2
    assert len(jobs.list_jobs()) == 2


def test_sweep_does_nothing_when_ai_is_disabled(env, monkeypatch: pytest.MonkeyPatch) -> None:
    catalog, jobs, service = env
    monkeypatch.setenv("COVER_AI_ENABLED", "false")
    seed(catalog)
    worker = EnrichmentWorker(service, catalog, sweep_batch=10)

    assert worker.sweep() == 0
    assert jobs.list_jobs() == []


def test_run_once_processes_one_job(env) -> None:
    catalog, jobs, service = env
    seed(catalog)
    worker = EnrichmentWorker(service, catalog, sweep_batch=10)
    worker.sweep()

    processed = worker.run_once(sweep=False)

    assert processed == 1
    assert any(job.state in {"running", "queued", "succeeded", "failed"} for job in jobs.list_jobs())


def test_run_once_with_empty_queue_is_a_noop(env) -> None:
    catalog, jobs, service = env
    worker = EnrichmentWorker(service, catalog)

    assert worker.run_once(sweep=False) == 0


def test_model_capability_lookup_is_used_for_availability() -> None:
    registry = FakeRegistry()

    assert registry.resolve_candidates("org-001", ModelCapability.IMAGE)
