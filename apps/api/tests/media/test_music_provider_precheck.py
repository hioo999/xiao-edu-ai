"""Fail-fast guard for media capabilities without a configured provider."""

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app
from apps.api.app.media.jobs import MediaJobLedger
from apps.api.app.models.registry import ModelCapability, ModelProvider, ProviderRegistry, SecretVault


def registry_with(*capabilities: ModelCapability, storage_path=None, key: bytes | None = None) -> ProviderRegistry:
    registry = ProviderRegistry(SecretVault(key or Fernet.generate_key()), storage_path=storage_path)
    for index, capability in enumerate(capabilities):
        registry.register(ModelProvider(
            f"provider-{index}", None, capability, "domestic", 1, "private-key",
            provider_kind="custom", model_id="test-model",
        ))
    return registry


def build_client(registry: ProviderRegistry):
    auth = AuthService(users={
        "student-001": UserRecord("student-001", "org-001", "student", hash_password("password")),
    })
    ledger = MediaJobLedger()
    client = TestClient(create_app(auth, registry, media_ledger=ledger))
    token = client.post("/auth/login", json={"username": "student-001", "password": "password"}).json()["accessToken"]
    return client, {"Authorization": f"Bearer {token}"}, ledger


def test_music_job_fails_fast_with_chinese_hint_when_no_music_provider() -> None:
    client, headers, ledger = build_client(registry_with(ModelCapability.TEXT))

    response = client.post("/media/jobs", headers=headers, json={"kind": "music", "prompt": "星星歌", "title": "星星歌"})

    assert response.status_code == 503
    assert "AI 音乐" in response.json()["detail"]
    assert "联系老师" in response.json()["detail"]
    assert client.get("/media/jobs", headers=headers).json()["jobs"] == []
    assert ledger.list_pending() == []


def test_other_media_kinds_get_their_own_hint() -> None:
    client, headers, _ = build_client(registry_with(ModelCapability.TEXT))

    image = client.post("/media/jobs", headers=headers, json={"kind": "image", "prompt": "星空"})
    video = client.post("/media/jobs", headers=headers, json={"kind": "video", "prompt": "星空"})

    assert image.status_code == 503 and "AI 绘画" in image.json()["detail"]
    assert video.status_code == 503 and "AI 视频" in video.json()["detail"]


def test_music_job_is_accepted_when_a_music_provider_exists() -> None:
    client, headers, _ = build_client(registry_with(ModelCapability.TEXT, ModelCapability.MUSIC))

    response = client.post("/media/jobs", headers=headers, json={"kind": "music", "prompt": "星星歌", "title": "星星歌"})

    assert response.status_code == 202
    job = client.get(f"/media/jobs/{response.json()['jobId']}", headers=headers).json()
    assert job["providerId"] == "provider-1"


def test_empty_registry_keeps_the_uninitialised_deployment_behaviour() -> None:
    """A brand new install with no provider row at all is not a capability gap."""

    client, headers, _ = build_client(registry_with())

    assert client.post("/media/jobs", headers=headers, json={"kind": "image", "prompt": "星空"}).status_code == 202


def test_provider_with_an_undecryptable_key_still_counts_as_configured(tmp_path) -> None:
    """Production has exactly this shape: one text row sealed by an old key."""

    path = tmp_path / "platform.db"
    registry_with(ModelCapability.TEXT, storage_path=path)
    reopened = registry_with(storage_path=path)  # a fresh key cannot decrypt the row

    assert reopened.unreadable_provider_ids == ["provider-0"]
    assert reopened.public_providers() == []
    client, headers, _ = build_client(reopened)
    response = client.post("/media/jobs", headers=headers, json={"kind": "music", "prompt": "星星歌", "title": "星星歌"})

    assert response.status_code == 503
    assert "AI 音乐" in response.json()["detail"]


def test_worker_failure_message_is_student_readable_when_registry_is_empty() -> None:
    """The uninitialised-registry path still reaches the worker; it must not show English."""

    from apps.api.app.media.gateway import MediaProviderGateway
    from apps.api.app.media.jobs import JobState
    from apps.api.app.media.worker import MediaGenerationWorker
    from apps.api.app.projects.catalog import CreativeAssetCatalog

    registry = registry_with()
    ledger = MediaJobLedger()
    job = ledger.create("music", "student-001", organization_id="org-001", prompt="星星歌", lyrics="星星亮晶晶")
    worker = MediaGenerationWorker(ledger, registry, CreativeAssetCatalog(), MediaProviderGateway(registry))
    worker.process_once()

    failed = ledger.get(job.job_id)
    assert failed.state is JobState.FAILED
    assert "AI 音乐" in (failed.error or "")
    assert "配置" in (failed.error or "")
