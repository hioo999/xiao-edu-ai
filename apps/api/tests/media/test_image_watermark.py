"""封面请求体：火山水印必须关掉，其它供应商不能收到这个字段。

线上抽查发现两张 AI 封面右下角带「AI生成」水印——火山 ``doubao-seedream-4-0``
的 ``watermark`` 默认是 true，而请求体里从来没传过。这里用录制请求体的 fake client
把两种供应商的请求体都钉住：只对 doubao 传，其它兼容 OpenAI 协议的供应商传了会 400。
"""
from __future__ import annotations

from types import SimpleNamespace

from cryptography.fernet import Fernet

from apps.api.app.media.gateway import MediaProviderGateway
from apps.api.app.media.jobs import MediaJob
from apps.api.app.models.registry import ModelCapability, ModelProvider, ProviderRegistry, SecretVault


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _RecordingClient:
    """只回一个合法的图片响应，把每次请求的 json 请求体原样记下来。"""

    def __init__(self) -> None:
        self.bodies: list[dict] = []
        self.urls: list[str] = []

    def post(self, url: str, headers=None, json=None, **kwargs):
        self.urls.append(url)
        self.bodies.append(dict(json or {}))
        return _FakeResponse({"data": [{"url": "https://example.test/cover.png"}]})


def _provider(provider_kind: str, *, model_id: str = "doubao-seedream-4-0") -> ModelProvider:
    return ModelProvider(
        f"provider-{provider_kind}",
        None,
        ModelCapability.IMAGE,
        "domestic",
        1,
        "test-api-key",
        provider_kind=provider_kind,
        model_id=model_id,
        base_url="https://ark.cn-beijing.volces.com",
    )


def _gateway(provider: ModelProvider) -> tuple[MediaProviderGateway, _RecordingClient]:
    registry = ProviderRegistry(SecretVault(Fernet.generate_key()))
    registry.register(provider)
    client = _RecordingClient()
    return MediaProviderGateway(registry, client=client), client


def _image_job(**overrides) -> MediaJob:
    job = MediaJob(job_id="job-1", kind="image", owner_user_id="student-001", organization_id="org-001", prompt="一只橘猫在窗台上打盹")
    for key, value in overrides.items():
        setattr(job, key, value)
    return job


def test_doubao_image_request_turns_the_watermark_off() -> None:
    provider = _provider("doubao")
    gateway, client = _gateway(provider)

    result = gateway.submit(provider, _image_job(aspect_ratio="16:9"))

    assert result.state == "succeeded"
    body = client.bodies[0]
    assert body["watermark"] is False, "火山默认会打「AI生成」水印，必须显式关掉"
    # 火山的既有字段一个都不能少
    assert body["model"] == "doubao-seedream-4-0"
    assert body["response_format"] == "url"
    assert body["prompt"] == "一只橘猫在窗台上打盹"
    assert body["size"] == "2848x1600"


def test_doubao_without_aspect_ratio_still_sends_watermark_false() -> None:
    """尺寸是可选的，水印不是：没给比例时也不能漏掉 watermark。"""
    provider = _provider("doubao")
    gateway, client = _gateway(provider)

    gateway.submit(provider, _image_job())

    body = client.bodies[0]
    assert body["watermark"] is False
    assert "size" not in body


def test_doubao_reference_image_keeps_the_image_field() -> None:
    provider = _provider("doubao")
    gateway, client = _gateway(provider)

    gateway.submit(provider, _image_job(reference_image_url="https://example.test/ref.png"))

    body = client.bodies[0]
    assert body["image"] == "https://example.test/ref.png"
    assert body["watermark"] is False


def test_openai_compatible_image_request_never_carries_watermark() -> None:
    """其它兼容 OpenAI 协议的供应商不认 watermark，传了可能直接 400。"""
    provider = _provider("openai_compatible", model_id="gpt-image-1")
    gateway, client = _gateway(provider)

    result = gateway.submit(provider, _image_job(aspect_ratio="16:9"))

    assert result.state == "succeeded"
    body = client.bodies[0]
    assert "watermark" not in body
    # 也不该收到火山的 size 档位与 image 字段
    assert "size" not in body


def test_openai_compatible_reference_image_uses_image_url() -> None:
    provider = _provider("openai_compatible", model_id="gpt-image-1")
    gateway, client = _gateway(provider)

    gateway.submit(provider, _image_job(reference_image_url="https://example.test/ref.png"))

    body = client.bodies[0]
    assert body["image_url"] == "https://example.test/ref.png"
    assert "image" not in body
    assert "watermark" not in body
