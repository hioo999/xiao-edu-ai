from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

import datetime
import hashlib
import hmac
import json

from apps.api.app.models.registry import ModelProvider, ProviderRegistry

from .jobs import MediaJob
from .reference_images import reference_data_uri
import os


@dataclass(frozen=True)
class MediaGenerationResult:
    state: str
    preview_url: str = ""
    external_task_id: str | None = None
    lyrics: str = ""
    duration_seconds: int | None = None


class MediaProviderGateway:
    """Vendor boundary for media generation; credentials never leave the server."""

    _DOUBAO_IMAGE_SIZES = {"1:1": "2048x2048", "16:9": "2848x1600", "9:16": "1600x2848", "3:4": "1728x2304", "4:3": "2304x1728"}

    def __init__(self, registry: ProviderRegistry, client: httpx.Client | None = None) -> None:
        self._registry = registry
        self._client = client or httpx.Client(timeout=90, trust_env=False)

    def submit(self, provider: ModelProvider, job: MediaJob) -> MediaGenerationResult:
        if provider.provider_kind not in {"doubao", "custom", "openai_compatible", "qwen", "volc_music"}:
            raise ValueError(f"unsupported media provider kind: {provider.provider_kind}")
        reference_url = job.reference_image_url
        public_references = f"{os.getenv('PUBLIC_API_BASE_URL', 'http://localhost:8000').rstrip('/')}/generated-assets/references/"
        if provider.provider_kind == "doubao" and reference_url and reference_url.startswith(public_references):
            reference_url = reference_data_uri(reference_url, job.organization_id, job.owner_user_id)
        if job.kind == "image":
            response = self._client.post(
                self._endpoint(provider, "/images/generations"),
                headers=self._headers(provider),
                json={
                    "model": provider.model_id,
                    "prompt": job.prompt,
                    "response_format": "url",
                    # 参考图字段名按供应商区分：火山认 ``image``（base64/URL），OpenAI 协议认 ``image_url``。
                    **({"image" if provider.provider_kind == "doubao" else "image_url": reference_url} if reference_url else {}),
                    # 尺寸同理：只有火山有这套档位。
                    **({"size": self._DOUBAO_IMAGE_SIZES[job.aspect_ratio]} if provider.provider_kind == "doubao" and job.aspect_ratio else {}),
                    # 火山 ``doubao-seedream-4-0`` 默认在右下角打「AI生成」水印，给家长看的展厅
                    # 封面不能带水印。只有火山认这个字段，其它兼容 OpenAI 协议的供应商传了会 400。
                    **({"watermark": False} if provider.provider_kind == "doubao" else {}),
                },
            )
            response.raise_for_status()
            return MediaGenerationResult(state="succeeded", preview_url=self._image_url(response.json()))
        if job.kind == "video":
            response = self._client.post(
                self._endpoint(provider, "/contents/generations/tasks"),
                headers=self._headers(provider),
                json={"model": provider.model_id, "content": [{"type": "text", "text": job.prompt}, *([{"type": "image_url", "image_url": {"url": reference_url}}] if reference_url else [])], "ratio": job.aspect_ratio or "16:9", "duration": job.video_duration_seconds or 5},
            )
            response.raise_for_status()
            task_id = self._task_id(response.json())
            return MediaGenerationResult(state="running", external_task_id=task_id)
        if job.kind == "voice":
            response = self._client.post(
                self._endpoint(provider, "/audio/speech"),
                headers=self._headers(provider),
                json={"model": provider.model_id, "input": job.prompt, "voice": "alloy", "response_format": "mp3"},
            )
            response.raise_for_status()
            return MediaGenerationResult(state="succeeded", preview_url=self._audio_url(response.json()))
        if job.kind == "music":
            if provider.provider_kind == "volc_music":
                return self._submit_volc(provider, job)
            if provider.provider_kind == "qwen" and provider.model_id in {"fun-music-v1", "fun-music-preview"}:
                response = self._client.post(
                    self._endpoint(provider, "/services/audio/music/generation"),
                    headers=self._headers(provider),
                    json={"model": provider.model_id, "input": {"lyrics": job.lyrics} if provider.model_id == "fun-music-v1" and job.lyrics else {"prompt": job.prompt}},
                )
                response.raise_for_status()
                payload = response.json()
                return MediaGenerationResult(state="succeeded", preview_url=self._audio_url(payload), lyrics=self._lyrics(payload), duration_seconds=self._duration_seconds(payload))
            response = self._client.post(
                self._endpoint(provider, "/audio/music/generations"),
                headers=self._headers(provider),
                json={"model": provider.model_id, "prompt": job.prompt, "response_format": "url"},
            )
            response.raise_for_status()
            payload = response.json()
            return MediaGenerationResult(state="succeeded", preview_url=self._audio_url(payload), lyrics=self._lyrics(payload), duration_seconds=self._duration_seconds(payload))
        raise ValueError(f"unsupported media kind: {job.kind}")

    def poll(self, provider: ModelProvider, external_task_id: str) -> MediaGenerationResult:
        if provider.provider_kind not in {"doubao", "custom", "openai_compatible", "qwen", "volc_music"}:
            raise ValueError(f"unsupported media provider kind: {provider.provider_kind}")
        if provider.provider_kind == "volc_music":
            return self._poll_volc(provider, external_task_id)
        response = self._client.get(
            self._endpoint(provider, "/contents/generations/tasks"),
            headers=self._headers(provider),
            params=[("filter.task_ids", external_task_id)],
        )
        response.raise_for_status()
        payload = response.json()
        task = self._task(payload, external_task_id)
        state = str(task.get("status") or task.get("state") or "running").lower()
        if state in {"succeeded", "success", "completed"}:
            return MediaGenerationResult(state="succeeded", preview_url=self._video_url(task))
        if state in {"failed", "error", "cancelled"}:
            raise ValueError(str(task.get("error") or task.get("message") or "provider video generation failed"))
        return MediaGenerationResult(state="running")

    def _headers(self, provider: ModelProvider) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._registry.secret_key(provider.provider_id)}", "Content-Type": "application/json"}

    @staticmethod
    def _endpoint(provider: ModelProvider, path: str) -> str:
        base_url = provider.base_url.rstrip("/")
        if provider.provider_kind == "doubao" and not base_url.endswith("/api/v3"):
            base_url = f"{base_url}/api/v3"
        return f"{base_url}{path}"

    @staticmethod
    def _image_url(payload: dict[str, Any]) -> str:
        try:
            value = payload["data"][0]["url"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("provider returned an invalid image response") from exc
        if not isinstance(value, str) or not value:
            raise ValueError("provider returned an empty image URL")
        return value

    @staticmethod
    def _task_id(payload: dict[str, Any]) -> str:
        for key in ("id", "task_id", "taskId"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                return value
        raise ValueError("provider returned no video task ID")

    @staticmethod
    def _video_url(payload: dict[str, Any]) -> str:
        candidates = [
            payload.get("video_url"),
            payload.get("url"),
            payload.get("content", {}).get("video_url") if isinstance(payload.get("content"), dict) else None,
            payload.get("output", {}).get("video_url") if isinstance(payload.get("output"), dict) else None,
        ]
        for value in candidates:
            if isinstance(value, str) and value:
                return value
        raise ValueError("provider returned no video URL")

    @staticmethod
    def _audio_url(payload: dict[str, Any]) -> str:
        output = payload.get("output") if isinstance(payload.get("output"), dict) else {}
        output_audio = output.get("audio") if isinstance(output.get("audio"), dict) else {}
        candidates = [
            output_audio.get("url"),
            payload.get("audio_url"),
            payload.get("audioUrl"),
            payload.get("url"),
            payload.get("output", {}).get("audio_url") if isinstance(payload.get("output"), dict) else None,
            payload.get("data", [{}])[0].get("url") if isinstance(payload.get("data"), list) and payload.get("data") and isinstance(payload.get("data")[0], dict) else None,
        ]
        for value in candidates:
            if isinstance(value, str) and value:
                return value
        encoded = payload.get("base64") or payload.get("audio") or payload.get("data")
        if isinstance(encoded, str) and encoded:
            return encoded if encoded.startswith("data:") else f"data:audio/mpeg;base64,{encoded}"
        raise ValueError("provider returned no audio URL")

    @staticmethod
    def _lyrics(payload: dict[str, Any]) -> str:
        values: list[Any] = [payload.get("lyrics"), payload.get("lyric")]
        if isinstance(payload.get("output"), dict):
            values.append(payload["output"].get("lyrics"))
            extra_info = payload["output"].get("extra_info")
            if isinstance(extra_info, dict):
                values.append(extra_info.get("lyrics"))
        if isinstance(payload.get("data"), list) and payload["data"] and isinstance(payload["data"][0], dict):
            values.append(payload["data"][0].get("lyrics"))
        return next((value.strip() for value in values if isinstance(value, str) and value.strip()), "")

    @staticmethod
    def _duration_seconds(payload: dict[str, Any]) -> int | None:
        values: list[Any] = [payload.get("duration"), payload.get("duration_seconds"), payload.get("durationSeconds")]
        if isinstance(payload.get("output"), dict):
            values.extend([payload["output"].get("duration"), payload["output"].get("duration_seconds")])
        if isinstance(payload.get("usage"), dict):
            values.append(payload["usage"].get("duration"))
        for value in values:
            try:
                seconds = int(float(value))
            except (TypeError, ValueError):
                continue
            if seconds >= 0:
                return seconds
        return None

    @staticmethod
    def _task(payload: dict[str, Any], external_task_id: str) -> dict[str, Any]:
        items = payload.get("items") or payload.get("data")
        if not isinstance(items, list):
            raise ValueError("provider returned an invalid video task response")
        for item in items:
            if isinstance(item, dict) and item.get("id") == external_task_id:
                return item
        raise ValueError("provider returned no matching video task")

    # --- 火山引擎 AI 音乐生成大模型（imagination 服务，AK/SK 签名体系） ---
    # 与 qwen/doubao 的 Bearer 体系不同，火山用 HMAC-SHA256 签名（Signature V4）。
    # 供应商的 api_key 约定存为 "ACCESS_KEY_ID:SECRET_ACCESS_KEY"。
    # 歌曲：GenSongForTime（后付费，0.002 元/秒）；纯音乐：GenBGMForTime。

    @staticmethod
    def _volc_credentials(provider: ModelProvider) -> tuple[str, str]:
        raw = provider.api_key
        if ":" not in raw:
            raise ValueError("火山音乐供应商的 API Key 需为 ACCESS_KEY_ID:SECRET_ACCESS_KEY 格式")
        access_key_id, secret_access_key = raw.split(":", 1)
        return access_key_id.strip(), secret_access_key.strip()

    @staticmethod
    def _volc_action(provider: ModelProvider) -> str:
        model_id = (provider.model_id or "").strip()
        if model_id == "GenSongV4":
            return "GenSongV4"
        if model_id in {"GenBGMForTime", "GenBGM"}:
            return "GenBGMForTime"
        return "GenSongForTime"

    @staticmethod
    def _volc_sign(access_key_id: str, secret_access_key: str, method: str, query: dict[str, object], body_str: str) -> dict[str, str]:
        host = "open.volcengineapi.com"
        service = "imagination"
        region = "cn-beijing"
        content_type = "application/json"

        def norm_query(params: dict[str, object]) -> str:
            from urllib.parse import quote

            parts: list[str] = []
            for key in sorted(params.keys()):
                value = params[key]
                if isinstance(value, list):
                    for item in value:
                        parts.append(f"{quote(key, safe='-_.~')}={quote(str(item), safe='-_.~')}")
                else:
                    parts.append(f"{quote(key, safe='-_.~')}={quote(str(value), safe='-_.~')}")
            return "&".join(parts).replace("+", "%20")

        x_date = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        short_x_date = x_date[:8]
        x_content_sha256 = hashlib.sha256(body_str.encode("utf-8")).hexdigest()
        signed_headers = "content-type;host;x-content-sha256;x-date"
        canonical_request = "\n".join([
            method.upper(),
            "/",
            norm_query(query),
            "\n".join([
                "content-type:" + content_type,
                "host:" + host,
                "x-content-sha256:" + x_content_sha256,
                "x-date:" + x_date,
            ]),
            "",
            signed_headers,
            x_content_sha256,
        ])
        hashed_canonical = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
        credential_scope = "/".join([short_x_date, region, service, "request"])
        string_to_sign = "\n".join(["HMAC-SHA256", x_date, credential_scope, hashed_canonical])
        k_date = hmac.new(secret_access_key.encode("utf-8"), short_x_date.encode("utf-8"), hashlib.sha256).digest()
        k_region = hmac.new(k_date, region.encode("utf-8"), hashlib.sha256).digest()
        k_service = hmac.new(k_region, service.encode("utf-8"), hashlib.sha256).digest()
        k_signing = hmac.new(k_service, b"request", hashlib.sha256).digest()
        signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
        authorization = "HMAC-SHA256 Credential={}/{}, SignedHeaders={}, Signature={}".format(
            access_key_id, credential_scope, signed_headers, signature
        )
        return {
            "X-Content-Sha256": x_content_sha256,
            "X-Date": x_date,
            "Content-Type": content_type,
            "Authorization": authorization,
        }

    def _submit_volc(self, provider: ModelProvider, job: MediaJob) -> MediaGenerationResult:
        access_key_id, secret_access_key = self._volc_credentials(provider)
        action = self._volc_action(provider)
        query = {"Action": action, "Version": "2024-08-12"}
        body: dict[str, object] = {}
        if action == "GenBGMForTime":
            body["Text"] = (job.lyrics or job.prompt or "").strip()
            body["Version"] = "v5.0"
            body["VodFormat"] = "mp3"
        elif job.lyrics and job.lyrics.strip():
            body["Lyrics"] = job.lyrics.strip()
        elif job.prompt and job.prompt.strip():
            body["Prompt"] = job.prompt.strip()
        else:
            raise ValueError("生成音乐需要歌词或提示词")
        if action != "GenBGMForTime":
            body["ModelVersion"] = "v4.3"
            body["VodFormat"] = "mp3"
            body["Lang"] = "Chinese"
        body_str = json.dumps(body, ensure_ascii=False)
        headers = self._volc_sign(access_key_id, secret_access_key, "POST", query, body_str)
        response = self._client.post("https://open.volcengineapi.com/", params=query, headers=headers, content=body_str)
        response.raise_for_status()
        payload = response.json()
        if payload.get("Code") not in (0, None):
            raise ValueError(f"火山音乐生成失败（{payload.get('Code')}）：{payload.get('Message') or '未知错误'}")
        task_id = (payload.get("Result") or {}).get("TaskID")
        if not task_id:
            raise ValueError("火山音乐生成未返回任务 ID，请稍后重试")
        return MediaGenerationResult(state="running", external_task_id=task_id)

    def _poll_volc(self, provider: ModelProvider, external_task_id: str) -> MediaGenerationResult:
        access_key_id, secret_access_key = self._volc_credentials(provider)
        query = {"Action": "QuerySong", "Version": "2024-08-12"}
        body_str = json.dumps({"TaskID": external_task_id})
        headers = self._volc_sign(access_key_id, secret_access_key, "POST", query, body_str)
        response = self._client.post("https://open.volcengineapi.com/", params=query, headers=headers, content=body_str)
        response.raise_for_status()
        payload = response.json()
        if payload.get("Code") not in (0, None):
            raise ValueError(f"火山音乐任务查询失败（{payload.get('Code')}）：{payload.get('Message') or '未知错误'}")
        result = payload.get("Result") or {}
        status = result.get("Status")
        if status in (0, 1):
            return MediaGenerationResult(state="running")
        if status == 3:
            reason = result.get("FailureReason") or {}
            message = reason.get("Msg") or payload.get("Message") or "火山音乐生成失败"
            raise ValueError(f"火山音乐生成失败：{message}")
        if status == 2:
            detail = result.get("SongDetail") or {}
            audio_url = detail.get("AudioUrl")
            if not audio_url:
                raise ValueError("火山音乐生成成功但未返回音频地址")
            duration = detail.get("Duration")
            return MediaGenerationResult(
                state="succeeded",
                preview_url=audio_url,
                lyrics=detail.get("Lyrics") or "",
                duration_seconds=int(duration) if isinstance(duration, (int, float)) else None,
            )
        raise ValueError(f"火山音乐任务返回未知状态：{status}")
