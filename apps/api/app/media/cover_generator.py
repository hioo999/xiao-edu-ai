"""无会话（session-less）封面图生成。

为什么不能复用 ``media.routes`` 的下单流程：那条链路绑会话、绑学生积分账本，
而封面是平台运维成本——为每件作品扣学生积分是不可接受的。这里直接调用
``MediaProviderGateway.submit``（它只依赖 provider 与 job 两个值对象），用
**临时未落库**的 ``MediaJob`` 完成一次无痕生成，只留 ``ModelCallLog`` 的成本痕迹。

封面必须落在 ``/generated-assets/`` 下并以**相对路径**回写 ``cover_url``：
``gallery/routes.py`` 的 ``LEGACY_HOSTS`` 会把含 ``://127.0.0.1`` 或
``://localhost`` 的绝对 URL 直接判空丢弃，回写绝对 URL 等于展厅没有封面。
"""

from __future__ import annotations

import base64
import logging
import os
from pathlib import Path
import uuid

import httpx

from apps.api.app.models.calls import ModelCallLog
from apps.api.app.models.registry import ModelCapability, ProviderRegistry

from .cover_image import to_cover_webp
from .gateway import MediaProviderGateway
from .jobs import MediaJob
from .storage import AssetStore, build_asset_store

_LOGGER = logging.getLogger(__name__)

#: 生成封面用的宽高比。4:3 与展厅卡片一致，裁切损失最小。
COVER_ASPECT_RATIO = "4:3"

#: 没有可用图像模型时的固定文案（前端直接展示）。
NO_MODEL_MESSAGE = "没有可用的图像生成模型"

#: 封面落盘后的固定后缀。``media/storage.py`` 的 CONTENT_TYPE_SUFFIXES 把
#: ``image/webp`` 映射成 ``.webp``，两种存储实现因此产出一致的文件名。
COVER_SUFFIX = ".webp"


class CoverGenerationError(RuntimeError):
    """封面生成失败（可重试）。"""


class NoImageProviderError(CoverGenerationError):
    """组织内没有任何可用的图像生成模型（**不可重试**）。"""


def _log_prompt(prompt: str) -> str:
    """结构化日志只打前 60 字，避免提示词全文进日志。"""
    return (prompt or "")[:60]


def generate_cover_image(prompt: str, organization_id: str, owner_user_id: str, providers: ProviderRegistry, *, gateway: MediaProviderGateway | None = None, store: AssetStore | None = None, call_log: ModelCallLog | None = None, reference: str = "") -> str:
    """生成封面并落盘，返回相对 URL ``/generated-assets/cover-<hex>.webp``。

    与设计文档的 ``-> bytes`` 有意不同：本函数负责「出图 + 落盘 + 转 WebP + 清理
    临时文件」整条流水线，只返回 bytes 无法表达落盘结果，调用方还得再猜一次
    文件名；而「``cover_url`` 必须是相对路径」是硬约束，直接返回它就是唯一
    不会传错的形式。需要纯图片字节时用 :func:`store_cover_webp` 的同源实现。
    """
    candidates = providers.resolve_candidates(organization_id, ModelCapability.IMAGE) if providers is not None else []
    if not candidates:
        raise NoImageProviderError(NO_MODEL_MESSAGE)
    media_gateway = gateway or MediaProviderGateway(providers)
    asset_store = store or build_asset_store()
    job_id = f"cover-{uuid.uuid4().hex[:12]}"
    # 有关联作品就记作品号，没有才退回本次封面任务号；报表要能回答「这个封面是谁的花费」。
    call_reference = reference or job_id
    last_error = ""
    for provider in candidates:
        job = MediaJob(
            job_id=job_id,
            kind="image",
            owner_user_id=owner_user_id,
            organization_id=organization_id,
            prompt=prompt,
            aspect_ratio=COVER_ASPECT_RATIO,
        )
        try:
            result = media_gateway.submit(provider, job)
        except Exception as exc:  # 供应商异常种类极多，逐个兜住继续试下一个
            last_error = (str(exc)[:200] or exc.__class__.__name__)
            _log_call(call_log, organization_id, provider, call_reference, "failed")
            _LOGGER.warning("封面生成失败（provider=%s）：%s；prompt=%s", provider.provider_id, last_error, _log_prompt(prompt))
            continue
        if result.state != "succeeded" or not result.preview_url:
            last_error = f"供应商未返回图片（{result.state}）"
            _log_call(call_log, organization_id, provider, call_reference, "failed")
            continue
        try:
            temp_url = asset_store.persist(job_id, result.preview_url)
            raw = _read_persisted(temp_url)
            if raw is None:
                raise CoverGenerationError("封面落盘后读取失败")
            cover_url = store_cover_webp(raw, store=asset_store)
        except Exception as exc:
            last_error = (str(exc)[:200] or exc.__class__.__name__)
            _log_call(call_log, organization_id, provider, call_reference, "failed")
            _LOGGER.warning("封面后处理失败（provider=%s）：%s", provider.provider_id, last_error)
            continue
        finally:
            _delete_persisted(job_id)
        _log_call(call_log, organization_id, provider, call_reference, "succeeded")
        return cover_url
    raise CoverGenerationError(last_error or "封面生成失败")


def store_cover_webp(raw: bytes, *, store: AssetStore | None = None) -> str:
    """把任意图片字节转成 WebP 封面并落盘，返回相对 URL。

    ``origin``（已有预览图）与 ``doc_embed``（课件内嵌图）两条来源都走这里，
    保证三种来源产出的封面文件名形状一致：``cover-<hex>.webp``。
    """
    payload = to_cover_webp(raw)
    if not payload:
        raise CoverGenerationError("图片无法转换为封面")
    asset_store = store or build_asset_store()
    name = f"cover-{uuid.uuid4().hex[:12]}"
    # 走 data URI 而不是直接写文件：这样本地存储与腾讯 COS 存储共用一条路径，
    # 不必为了「写一个 WebP」在存储实现里再开一个方法。
    data_uri = "data:image/webp;base64," + base64.b64encode(payload).decode("ascii")
    asset_store.persist(name, data_uri)
    return f"/generated-assets/{name}{COVER_SUFFIX}"


def _generated_root() -> Path:
    return Path(os.getenv("GENERATED_ASSET_STORAGE_PATH", "var/generated-assets"))


def _read_persisted(url: str) -> bytes | None:
    """读取 ``persist()`` 刚写下的临时原图。

    本地存储直接读盘；远端存储（腾讯 COS）按返回的绝对 URL 下载。两条路都
    失败就返回 ``None``，由调用方判为这一次尝试失败。
    """
    filename = url.rsplit("/", 1)[-1].split("?", 1)[0]
    if filename:
        path = _generated_root() / filename
        try:
            if path.is_file():
                return path.read_bytes()
        except OSError:
            pass
    if url.startswith(("http://", "https://")):
        try:
            with httpx.Client(timeout=60, follow_redirects=True, trust_env=False) as client:
                response = client.get(url)
                response.raise_for_status()
                return response.content or None
        except (httpx.HTTPError, ValueError):
            return None
    return None


def _delete_persisted(job_id: str) -> None:
    """删掉临时原图，避免 generated-assets 里堆一批只有生成期用的中间文件。"""
    try:
        for path in _generated_root().glob(f"{job_id}.*"):
            path.unlink(missing_ok=True)
    except OSError:  # pragma: no cover - 删除失败不影响结果
        return


def _log_call(call_log: ModelCallLog | None, organization_id: str, provider, reference: str, outcome: str) -> None:
    """只留成本痕迹，不写 UsageLedger、不扣学生积分。

    ``reference`` 记封面任务号（``cover-<hex>``），与账本里可能出现的同值条目对得上；
    ``model_id`` 记真正被调用的模型，否则「同一个 provider 换了模型」在报表里看不出来。
    """
    if call_log is None:
        return
    try:
        call_log.record(organization_id, provider.provider_id, "image", outcome, model_id=getattr(provider, "model_id", "") or "", reference=reference)
    except Exception:  # pragma: no cover - 观测不该影响主流程
        _LOGGER.warning("记录封面模型调用失败（provider=%s）", provider.provider_id, exc_info=True)
