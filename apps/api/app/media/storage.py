from __future__ import annotations

from pathlib import Path
import base64
import binascii
import os
import re
from typing import Protocol
from urllib.parse import urlparse

import httpx


# Keep in sync with media/files.py MEDIA_TYPES: an extension outside that map
# would make the generated file permanently unreadable through the API.
CONTENT_TYPE_SUFFIXES = {
    "audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/wav": ".wav",
    "audio/x-wav": ".wav", "audio/wave": ".wav", "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a", "audio/ogg": ".ogg", "audio/webm": ".webm",
    "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif",
    "video/mp4": ".mp4", "video/webm": ".webm",
}
MEDIA_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mp3", ".wav", ".m4a", ".ogg"})


def sniff_media_suffix(head: bytes) -> str:
    """Last-resort type detection when a vendor sends neither a suffix nor a usable content type."""

    if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return ".mp3"
    if head.startswith(b"RIFF") and head[8:12] == b"WAVE":
        return ".wav"
    if head.startswith(b"OggS"):
        return ".ogg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head[4:8] == b"ftyp":
        return ".mp4"
    return ""


def suffix_for_url(source_url: str, content_type: str = "", head: bytes = b"") -> str:
    """Pick a real media extension for a vendor download.

    Music vendors commonly return a signed URL with no path suffix at all.
    Storing that as .bin makes the API answer application/octet-stream, and
    browsers refuse to play it even though the bytes are a valid MP3.
    """

    url_suffix = Path(urlparse(source_url).path).suffix.lower()
    if url_suffix in MEDIA_SUFFIXES:
        return url_suffix
    mime = content_type.split(";", 1)[0].strip().lower()
    return CONTENT_TYPE_SUFFIXES.get(mime) or sniff_media_suffix(head) or ".bin"


class AssetStore(Protocol):
    def persist(self, job_id: str, source_url: str) -> str: ...


class GeneratedAssetStore:
    """Copies expiring provider output URLs into platform-managed storage."""

    def __init__(self, root: str | Path, public_base_url: str) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._public_base_url = public_base_url.rstrip("/")

    def persist(self, job_id: str, source_url: str) -> str:
        if source_url.startswith("data:"):
            return self._persist_data_uri(job_id, source_url)
        parsed = urlparse(source_url)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("provider asset URL must use http or https")
        with httpx.stream("GET", source_url, timeout=180, follow_redirects=True, trust_env=False) as response:
            response.raise_for_status()
            chunks = response.iter_bytes()
            first = next(chunks, b"")
            suffix = suffix_for_url(source_url, response.headers.get("content-type", ""), first[:16])
            destination = self._root / f"{job_id}{suffix}"
            with destination.open("wb") as output:
                output.write(first)
                for chunk in chunks:
                    output.write(chunk)
        return f"{self._public_base_url}/generated-assets/{destination.name}"

    def _persist_data_uri(self, job_id: str, source: str) -> str:
        match = re.fullmatch(r"data:([^;,]+)(;base64)?,(.*)", source, re.DOTALL)
        if match is None or match.group(2) != ";base64":
            raise ValueError("provider data URI must be base64 encoded")
        try:
            payload = base64.b64decode(match.group(3), validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("provider returned invalid base64 media data") from exc
        if not payload:
            raise ValueError("provider returned empty media data")
        if len(payload) > 50 * 1024 * 1024:
            raise ValueError("provider media data exceeds the 50 MB limit")
        suffix = CONTENT_TYPE_SUFFIXES.get(match.group(1).lower(), ".bin")
        destination = self._root / f"{job_id}{suffix}"
        destination.write_bytes(payload)
        return f"{self._public_base_url}/generated-assets/{destination.name}"


class TencentCosAssetStore:
    """Stores generated work in a deployment-owned Tencent COS bucket."""

    def __init__(self, client: object, bucket: str, public_base_url: str, prefix: str = "generated-assets") -> None:
        self._client = client
        self._bucket = bucket
        self._public_base_url = public_base_url.rstrip("/")
        self._prefix = prefix.strip("/")

    def persist(self, job_id: str, source_url: str) -> str:
        content, suffix, content_type = self._download(source_url)
        key = f"{self._prefix}/{job_id}{suffix}"
        put_object = getattr(self._client, "put_object", None)
        if not callable(put_object):
            raise ValueError("Tencent COS client does not expose put_object")
        put_object(Bucket=self._bucket, Key=key, Body=content, ContentType=content_type)
        return f"{self._public_base_url}/{key}"

    @staticmethod
    def _download(source_url: str) -> tuple[bytes, str, str]:
        if source_url.startswith("data:"):
            match = re.fullmatch(r"data:([^;,]+);base64,(.*)", source_url, re.DOTALL)
            if match is None:
                raise ValueError("provider data URI must be base64 encoded")
            try:
                content = base64.b64decode(match.group(2), validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError("provider returned invalid base64 media data") from exc
            if not content or len(content) > 50 * 1024 * 1024:
                raise ValueError("provider media data is empty or exceeds the 50 MB limit")
            content_type = match.group(1).lower()
            return content, TencentCosAssetStore._suffix(content_type), content_type
        parsed = urlparse(source_url)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("provider asset URL must use http or https")
        with httpx.Client(timeout=180, follow_redirects=True, trust_env=False) as client:
            response = client.get(source_url)
            response.raise_for_status()
            content = response.content
            content_type = response.headers.get("content-type", "application/octet-stream").split(";", 1)[0].lower()
        if not content or len(content) > 50 * 1024 * 1024:
            raise ValueError("provider media data is empty or exceeds the 50 MB limit")
        return content, suffix_for_url(source_url, content_type, content[:16]), content_type

    @staticmethod
    def _suffix(content_type: str) -> str:
        return CONTENT_TYPE_SUFFIXES.get(content_type.lower(), ".bin")


def build_asset_store() -> AssetStore:
    """Build local storage by default, or Tencent COS when fully configured."""

    bucket = os.getenv("TENCENT_COS_BUCKET", "").strip()
    if not bucket:
        return GeneratedAssetStore(
            os.getenv("GENERATED_ASSET_STORAGE_PATH", "var/generated-assets"),
            os.getenv("PUBLIC_API_BASE_URL", "http://localhost:8000"),
        )
    region = os.getenv("TENCENT_COS_REGION", "").strip()
    secret_id = os.getenv("TENCENT_COS_SECRET_ID", "").strip()
    secret_key = os.getenv("TENCENT_COS_SECRET_KEY", "").strip()
    public_base_url = os.getenv("TENCENT_COS_PUBLIC_BASE_URL", "").strip()
    if not all((region, secret_id, secret_key, public_base_url)):
        raise RuntimeError("Tencent COS requires region, secret id, secret key, and public base URL")
    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError as exc:
        raise RuntimeError("Tencent COS support requires cos-python-sdk-v5") from exc
    client = CosS3Client(CosConfig(Region=region, SecretId=secret_id, SecretKey=secret_key))
    return TencentCosAssetStore(client, bucket, public_base_url, os.getenv("TENCENT_COS_PREFIX", "generated-assets"))
