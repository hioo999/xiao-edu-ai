"""Integration-style unit tests for the Volcano Engine (豆包音乐) music provider.

No network access: a fake httpx client captures the outgoing request and returns
canned responses, so we can assert the signed request shape and the gateway
mapping for both submit (async task creation) and poll (task status).
"""
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from apps.api.app.media.gateway import MediaProviderGateway
from apps.api.app.models.registry import ModelCapability, ModelProvider, ProviderRegistry, SecretVault


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _FakeClient:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[dict] = []

    def post(self, url: str, params=None, headers=None, content=None, json=None):
        payload = self._handler(url, params or {}, headers or {}, content)
        self.calls.append({"url": url, "params": params, "headers": headers, "content": content})
        return _FakeResponse(payload)


def _volc_provider(api_key: str = "AKIDTEST123:SKSECRET456") -> ModelProvider:
    return ModelProvider(
        "volc-music",
        None,
        ModelCapability.MUSIC,
        "domestic",
        1,
        api_key,
        provider_kind="volc_music",
        model_id="GenSongForTime",
        base_url="https://open.volcengineapi.com",
    )


def _job(lyrics: str = "", prompt: str = "") -> SimpleNamespace:
    return SimpleNamespace(kind="music", lyrics=lyrics, prompt=prompt, reference_image_url=None)


def _gateway() -> MediaProviderGateway:
    return MediaProviderGateway(ProviderRegistry(SecretVault(Fernet.generate_key())), client=_FakeClient(_noop))


def _noop(url, params, headers, content):
    return {"Code": 0, "Result": {"TaskID": "task-abc"}}


def test_volc_submit_uses_lyrics_and_signs_request():
    captured: dict = {}

    def handler(url, params, headers, content):
        captured["params"] = params
        captured["headers"] = headers
        captured["content"] = content
        return {"Code": 0, "Message": "success", "Result": {"TaskID": "task-abc"}}

    gateway = MediaProviderGateway(ProviderRegistry(SecretVault(Fernet.generate_key())), client=_FakeClient(handler))
    result = gateway.submit(_volc_provider(), _job(lyrics="一闪一闪亮晶晶"))

    assert result.state == "running"
    assert result.external_task_id == "task-abc"
    assert captured["params"]["Action"] == "GenSongForTime"
    assert captured["params"]["Version"] == "2024-08-12"
    auth = captured["headers"]["Authorization"]
    assert auth.startswith("HMAC-SHA256 Credential=AKIDTEST123/")
    assert "Signature=" in auth
    assert captured["headers"]["X-Content-Sha256"]
    assert captured["headers"]["X-Date"]
    body = __import__("json").loads(captured["content"])
    assert body["Lyrics"] == "一闪一闪亮晶晶"
    assert body["VodFormat"] == "mp3"
    assert body["Lang"] == "Chinese"
    assert body["ModelVersion"] == "v4.3"


def test_volc_submit_falls_back_to_prompt():
    captured: dict = {}

    def handler(url, params, headers, content):
        captured["content"] = content
        return {"Code": 0, "Result": {"TaskID": "t"}}

    gateway = MediaProviderGateway(ProviderRegistry(SecretVault(Fernet.generate_key())), client=_FakeClient(handler))
    gateway.submit(_volc_provider(), _job(prompt="一首关于星空的歌"))
    body = __import__("json").loads(captured["content"])
    assert body.get("Prompt") == "一首关于星空的歌"
    assert "Lyrics" not in body


def test_volc_submit_raises_on_error_code():
    def handler(url, params, headers, content):
        return {"Code": 50000001, "Message": "InputLyricsPlagiarized"}

    gateway = MediaProviderGateway(ProviderRegistry(SecretVault(Fernet.generate_key())), client=_FakeClient(handler))
    with pytest.raises(ValueError):
        gateway.submit(_volc_provider(), _job(lyrics="x"))


def test_volc_submit_requires_lyrics_or_prompt():
    gateway = _gateway()
    with pytest.raises(ValueError):
        gateway.submit(_volc_provider(), _job())


def test_volc_poll_succeeds_with_audio_url():
    def handler(url, params, headers, content):
        return {"Code": 0, "Result": {"Status": 2, "SongDetail": {"AudioUrl": "https://douyinvod.com/x.mp3", "Lyrics": "歌词", "Duration": 46.0}}}

    gateway = MediaProviderGateway(ProviderRegistry(SecretVault(Fernet.generate_key())), client=_FakeClient(handler))
    result = gateway.poll(_volc_provider(), "task-1")
    assert result.state == "succeeded"
    assert result.preview_url == "https://douyinvod.com/x.mp3"
    assert result.lyrics == "歌词"
    assert result.duration_seconds == 46


def test_volc_poll_still_running():
    def handler(url, params, headers, content):
        return {"Code": 0, "Result": {"Status": 1}}

    gateway = MediaProviderGateway(ProviderRegistry(SecretVault(Fernet.generate_key())), client=_FakeClient(handler))
    assert gateway.poll(_volc_provider(), "task-1").state == "running"


def test_volc_poll_failure_raises():
    def handler(url, params, headers, content):
        return {"Code": 0, "Result": {"Status": 3, "FailureReason": {"Code": 300061, "Msg": "InputLyricsPlagiarized"}}}

    gateway = MediaProviderGateway(ProviderRegistry(SecretVault(Fernet.generate_key())), client=_FakeClient(handler))
    with pytest.raises(ValueError):
        gateway.poll(_volc_provider(), "task-1")


def test_volc_credentials_require_colon():
    gateway = MediaProviderGateway(ProviderRegistry(SecretVault(Fernet.generate_key())))
    with pytest.raises(ValueError):
        gateway._volc_credentials(ModelProvider("p", None, ModelCapability.MUSIC, "domestic", 1, "no-colon-key", provider_kind="volc_music"))


def test_volc_bgm_action_uses_text_body():
    captured: dict = {}

    def handler(url, params, headers, content):
        captured["params"] = params
        captured["content"] = content
        return {"Code": 0, "Result": {"TaskID": "t"}}

    provider = ModelProvider("volc-bgm", None, ModelCapability.MUSIC, "domestic", 1, "AK:SK", provider_kind="volc_music", model_id="GenBGMForTime")
    gateway = MediaProviderGateway(ProviderRegistry(SecretVault(Fernet.generate_key())), client=_FakeClient(handler))
    gateway.submit(provider, _job(lyrics="咖啡馆背景音乐"))
    assert captured["params"]["Action"] == "GenBGMForTime"
    body = __import__("json").loads(captured["content"])
    assert body["Text"] == "咖啡馆背景音乐"
    assert body["Version"] == "v5.0"
