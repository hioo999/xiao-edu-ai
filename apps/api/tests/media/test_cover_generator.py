"""无会话封面生成：相对 URL、真实落盘、临时文件清理、无模型报错。"""

from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path

import pytest

from apps.api.app.media.cover_generator import (
    NO_MODEL_MESSAGE,
    CoverGenerationError,
    NoImageProviderError,
    generate_cover_image,
    store_cover_webp,
)
from apps.api.app.media.gateway import MediaGenerationResult
from apps.api.app.media.storage import GeneratedAssetStore
from apps.api.app.models.calls import ModelCallLog
from apps.api.app.models.registry import ModelCapability


def make_png(width: int = 800, height: int = 600) -> bytes:
    Image = pytest.importorskip("PIL.Image")
    buffer = BytesIO()
    Image.new("RGB", (width, height), (200, 120, 60)).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeProvider:
    provider_id = "prov-image"
    provider_kind = "custom"
    model_id = "img-1"


class FakeRegistry:
    def __init__(self, count: int = 1) -> None:
        self._count = count

    def resolve_candidates(self, organization_id, capability, *, allow_foreign: bool = False):
        if capability != ModelCapability.IMAGE:
            return []
        return [FakeProvider() for _ in range(self._count)]


class FakeMediaGateway:
    def __init__(self, *, error: Exception | None = None) -> None:
        self._error = error
        self.prompts: list[str] = []

    def submit(self, provider, job):
        self.prompts.append(job.prompt)
        assert job.aspect_ratio == "4:3"
        assert job.kind == "image"
        if self._error is not None:
            raise self._error
        return MediaGenerationResult(state="succeeded", preview_url="data:image/png;base64," + base64.b64encode(make_png()).decode())


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GeneratedAssetStore:
    root = tmp_path / "generated-assets"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("GENERATED_ASSET_STORAGE_PATH", str(root))
    return GeneratedAssetStore(root, "http://localhost:8000")


def test_generated_cover_returns_a_relative_url_and_writes_a_webp(store, tmp_path) -> None:
    call_log = ModelCallLog(tmp_path / "platform.db")

    url = generate_cover_image("画一个太阳系", "org-001", "student-001", FakeRegistry(), gateway=FakeMediaGateway(), store=store, call_log=call_log)

    assert url.startswith("/generated-assets/cover-") and url.endswith(".webp")
    # 绝对 URL 会被展厅的 LEGACY_HOSTS 判空丢弃，所以必须是相对路径
    assert "://" not in url
    from PIL import Image

    written = store._root / url.rsplit("/", 1)[-1]
    with Image.open(written) as image:
        assert image.format == "WEBP"
        assert image.size == (800, 600)


def test_temporary_original_is_deleted(store, tmp_path) -> None:
    generate_cover_image("画一个太阳系", "org-001", "student-001", FakeRegistry(), gateway=FakeMediaGateway(), store=store)

    leftovers = [path.name for path in store._root.iterdir() if path.suffix != ".webp"]
    assert leftovers == []


def test_model_call_is_logged_but_no_credits_are_touched(store, tmp_path) -> None:
    call_log = ModelCallLog(tmp_path / "platform.db")

    generate_cover_image("画一个太阳系", "org-001", "student-001", FakeRegistry(), gateway=FakeMediaGateway(), store=store, call_log=call_log)

    summary = call_log.summary("org-001")
    assert summary == [{"providerId": "prov-image", "modelId": "img-1", "capability": "image", "outcome": "succeeded", "count": 1, "inputTokens": 0, "outputTokens": 0}]


def test_cover_call_records_the_asset_it_belongs_to(store, tmp_path) -> None:
    """封面花费要能追到作品号；不给关联号时才退回本次封面任务号。"""
    call_log = ModelCallLog(tmp_path / "platform.db")

    generate_cover_image("画一个太阳系", "org-001", "student-001", FakeRegistry(), gateway=FakeMediaGateway(), store=store, call_log=call_log, reference="asset-abc")

    assert call_log.recent("org-001")[0].reference == "asset-abc"
    assert call_log.recent("org-001")[0].model_id == "img-1"


def test_missing_image_model_raises_a_clear_error(store) -> None:
    with pytest.raises(NoImageProviderError) as error:
        generate_cover_image("画一个太阳系", "org-001", "student-001", FakeRegistry(count=0), gateway=FakeMediaGateway(), store=store)

    assert str(error.value) == NO_MODEL_MESSAGE


def test_provider_failure_propagates_as_a_retryable_error(store) -> None:
    with pytest.raises(CoverGenerationError) as error:
        generate_cover_image("画一个太阳系", "org-001", "student-001", FakeRegistry(), gateway=FakeMediaGateway(error=RuntimeError("供应商 500")), store=store)

    assert not isinstance(error.value, NoImageProviderError)
    assert "500" in str(error.value)


def test_store_cover_webp_uses_the_same_file_name_shape(store) -> None:
    url = store_cover_webp(make_png(), store=store)

    assert url.startswith("/generated-assets/cover-") and url.endswith(".webp")
    assert (store._root / url.rsplit("/", 1)[-1]).is_file()


def test_store_cover_webp_rejects_undecodable_bytes(store) -> None:
    with pytest.raises(CoverGenerationError):
        store_cover_webp(b"not an image", store=store)
