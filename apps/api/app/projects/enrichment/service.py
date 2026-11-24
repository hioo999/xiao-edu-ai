"""富化子系统：封面与简介的编排层。

设计要点（见设计文档 T05–T08）：

* **决策单点**：一件作品的封面从哪来，只由 :meth:`EnrichmentService._cover_plan`
  判定一次，HTTP 接口与 worker 走同一条判定，避免「接口说会生成、worker 走了
  另一条路」。
* **失败不越界**：任何失败只写 ``cover_error``，绝不改 ``review_state`` /
  ``work_state`` / ``visibility``。封面生成失败绝不能延长审核等待。
* **锁定优先**：``cover_locked`` / ``summary_locked`` 为真时自动流程一律跳过，
  只有显式 ``force=True`` 才越。
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os

from apps.api.app.audit.service import AuditLog
from apps.api.app.media.cover_generator import NO_MODEL_MESSAGE, CoverGenerationError, NoImageProviderError, generate_cover_image, store_cover_webp
from apps.api.app.media.gateway import MediaProviderGateway
from apps.api.app.models.calls import ModelCallLog
from apps.api.app.models.gateway import ModelGateway
from apps.api.app.models.registry import ModelCapability, ProviderRegistry
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from apps.api.app.projects.catalog import CreativeAsset, CreativeAssetCatalog
from apps.api.app.projects.documents import extract_cover_image, extract_outline, validate_document_upload
from apps.api.app.projects.showcase_media import ShowcaseMediaStore
from apps.api.app.projects.title_normalizer import clean_filename, looks_like_filename

from . import prompts
from .jobs import JOB_KINDS, EnrichmentJob, EnrichmentJobStore, next_attempt_iso

_LOGGER = logging.getLogger(__name__)

#: 单件作品每个维度最多调用 3 次模型。
MAX_CALLS_PER_ASSET = 3
#: 每条任务最多尝试 3 次。
MAX_ATTEMPTS = 3
#: 默认日上限（张封面/天）。
DEFAULT_DAILY_LIMIT = 100

#: 封面来源枚举。
COVER_SOURCE_NONE = "none"
COVER_SOURCE_AI = "ai"
COVER_SOURCE_ORIGIN = "origin"
COVER_SOURCE_DOC_EMBED = "doc_embed"
#: 视频封面由前端 `<video src="...">#t=0.5` 直接显示首帧，本阶段不写入该枚举。
COVER_SOURCE_VIDEO_FRAME = "video_frame"

IMAGE_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "webp", "gif", "bmp"})


class EnrichmentRejected(Exception):
    """富化请求被规则拒绝。``status_code`` 由路由层直接透出。"""

    status_code = 409


class LockedError(EnrichmentRejected):
    """封面/简介已被手工锁定。"""

    status_code = 409


class PerAssetLimitError(EnrichmentRejected):
    """单件作品的模型调用次数已用满。"""

    status_code = 409


class DailyLimitError(EnrichmentRejected):
    """当日 AI 封面生成次数已达上限。"""

    status_code = 429


class NoModelError(EnrichmentRejected):
    """组织内没有可用的模型。"""

    status_code = 503


class EnrichmentUnavailable(Exception):
    """内部信号：没有可用模型，任务应一次性判失败且不重试。"""


@dataclass(frozen=True)
class EnqueueOutcome:
    job_id: str
    state: str
    deduplicated: bool

    def payload(self) -> dict[str, object]:
        return {"jobId": self.job_id, "state": self.state, "deduplicated": self.deduplicated}


def daily_limit() -> int:
    try:
        return max(1, int(os.getenv("COVER_AI_DAILY_LIMIT", str(DEFAULT_DAILY_LIMIT))))
    except ValueError:  # pragma: no cover - 环境变量写错时用默认值
        return DEFAULT_DAILY_LIMIT


def ai_enabled() -> bool:
    return os.getenv("COVER_AI_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}


class EnrichmentService:
    """封面 / 简介的编排服务。"""

    def __init__(
        self,
        catalog: CreativeAssetCatalog,
        jobs: EnrichmentJobStore,
        *,
        providers: ProviderRegistry | None = None,
        model_gateway: ModelGateway | None = None,
        media_gateway: MediaProviderGateway | None = None,
        call_log: ModelCallLog | None = None,
        audit_log: AuditLog | None = None,
        uploads: WorkArtifactStore | None = None,
        showcase_media: ShowcaseMediaStore | None = None,
    ) -> None:
        self._catalog = catalog
        self._jobs = jobs
        self._providers = providers
        self._model_gateway = model_gateway
        self._media_gateway = media_gateway
        self._call_log = call_log
        self._audit = audit_log
        self._uploads = uploads
        self._showcase_media = showcase_media

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------
    def cover_state(self, asset: CreativeAsset) -> dict[str, object]:
        return {"source": asset.cover_source or COVER_SOURCE_NONE, "locked": bool(asset.cover_locked), "error": asset.cover_error or ""}

    def summary_state(self, asset: CreativeAsset) -> dict[str, object]:
        return {"source": asset.summary_source or "", "locked": bool(asset.summary_locked), "hasSummary": bool(asset.summary)}

    def stats(self, organization_id: str) -> dict[str, object]:
        assets = self._catalog.list_organization(organization_id)
        cover_by_source: dict[str, int] = {}
        with_cover = 0
        with_summary = 0
        for asset in assets:
            source = asset.cover_source or COVER_SOURCE_NONE
            cover_by_source[source] = cover_by_source.get(source, 0) + 1
            if asset.cover_url or source not in {COVER_SOURCE_NONE, ""}:
                with_cover += 1
            if asset.summary:
                with_summary += 1
        job_stats = self._jobs.stats()
        return {
            "total": len(assets),
            "withCover": with_cover,
            "missingCover": len(assets) - with_cover,
            "coverBySource": cover_by_source,
            "withSummary": with_summary,
            "missingSummary": len(assets) - with_summary,
            "todayCoverCalls": self._jobs.count_today("cover"),
            "dailyLimit": daily_limit(),
            "pendingJobs": job_stats.get("pendingJobs", 0),
            "failedJobs": job_stats.get("failedJobs", 0),
            "lastError": job_stats.get("lastError", ""),
        }

    # ------------------------------------------------------------------
    # 入队
    # ------------------------------------------------------------------
    def enqueue(self, asset: CreativeAsset, kind: str, *, force: bool = False, prompt_override: str = "") -> EnqueueOutcome:
        """按规则校验并入队；被规则拒绝时抛 :class:`EnrichmentRejected`。"""
        if kind not in JOB_KINDS:
            raise ValueError(f"unsupported enrichment kind: {kind}")
        locked = asset.cover_locked if kind == "cover" else asset.summary_locked
        if locked and not force:
            raise LockedError("封面已被锁定，需先解锁" if kind == "cover" else "简介已被锁定，需先解锁")
        if not force and self._jobs.count_for_asset(asset.asset_id, kind) >= MAX_CALLS_PER_ASSET:
            raise PerAssetLimitError("这件作品的自动生成次数已用满，可手工填写")
        # 日上限与「没有模型」不是业务规则，而是事实约束：``force`` 越不过去。
        if kind == "cover":
            if self._jobs.count_today("cover") >= daily_limit():
                raise DailyLimitError("今日 AI 封面生成次数已达上限，请明天再试")
            if not self._image_candidates(asset.organization_id):
                raise NoModelError("没有可用的图像生成模型")
        if kind == "summary" and not self._has_text_model(asset.organization_id):
            raise NoModelError("没有可用的文字生成模型")
        job, deduplicated = self._jobs.enqueue(asset.asset_id, asset.organization_id, kind, force=force)
        if prompt_override and kind == "cover":
            # 覆盖提示词只影响这次任务，写入 cover_prompt 便于复现。
            self._catalog.apply_enrichment(asset.asset_id, asset.organization_id, cover_prompt=prompt_override[:800])
        self._record_audit(asset, "work.enrichment_queued")
        _LOGGER.info("富化任务入队 kind=%s asset=%s dedup=%s", kind, asset.asset_id, deduplicated)
        return EnqueueOutcome(job.job_id, job.state, deduplicated)

    def enqueue_quietly(self, asset: CreativeAsset, kind: str) -> EnqueueOutcome | None:
        """上传后自动入队：任何拒绝都不影响上传响应。

        没有模型是「这件作品注定不会有封面 / 简介」的事实约束，不是一次瞬时失败：
        这里顺手把原因写到资产上（封面写 ``cover_error``，简介没有独立错误列，
        写审计事件 ``work.enrichment_blocked``），否则后台只能看到「没有封面、
        也没有任务」，看不出为什么。
        """
        try:
            return self.enqueue(asset, kind)
        except NoModelError as exc:
            self._record_blocked(asset, kind, str(exc))
            _LOGGER.info("自动入队被跳过（没有可用模型）kind=%s asset=%s reason=%s", kind, asset.asset_id, exc)
            return None
        except EnrichmentRejected as exc:
            _LOGGER.info("自动入队被跳过 kind=%s asset=%s reason=%s", kind, asset.asset_id, exc)
            return None
        except Exception:  # pragma: no cover - 账本异常不该阻断上传
            _LOGGER.warning("自动入队失败 kind=%s asset=%s", kind, asset.asset_id, exc_info=True)
            return None

    def _record_blocked(self, asset: CreativeAsset, kind: str, reason: str) -> None:
        """把「没有模型」这个原因落到能被后台看见的地方。"""
        if kind == "cover":
            try:
                self._catalog.apply_enrichment(asset.asset_id, asset.organization_id, cover_error=reason[:200])
            except (KeyError, ValueError):  # pragma: no cover - 作品被并发删除
                pass
        self._record_audit(asset, "work.enrichment_blocked")

    # ------------------------------------------------------------------
    # 处理
    # ------------------------------------------------------------------
    def process(self, job: EnrichmentJob) -> None:
        """处理一条已认领（state=running）的任务。异常不抛出，只落账。"""
        try:
            asset = self._catalog.get(job.asset_id, job.organization_id, include_deleted=True)
        except KeyError:
            self._jobs.mark_failed(job.job_id, "作品已不存在")
            return
        if asset.deleted_at:
            self._jobs.mark_failed(job.job_id, "作品已在回收站")
            return
        try:
            if job.kind == "cover":
                self._process_cover(job, asset)
            else:
                self._process_summary(job, asset)
        except EnrichmentUnavailable as exc:
            # 没有可用模型：一次判失败，不进 3 次重试。
            self._fail(job, asset, str(exc), retryable=False)
        except Exception as exc:  # pragma: no cover - 兜底，worker 不该崩
            _LOGGER.warning("富化任务异常 job=%s kind=%s", job.job_id, job.kind, exc_info=True)
            self._fail(job, asset, str(exc) or exc.__class__.__name__)

    def process_once(self) -> bool:
        """认领并处理一条到期任务；返回是否真的处理了。"""
        job = self._jobs.claim_next()
        if job is None:
            return False
        self.process(job)
        return True

    # ------------------------------------------------------------------
    # 封面
    # ------------------------------------------------------------------
    def _process_cover(self, job: EnrichmentJob, asset: CreativeAsset) -> None:
        # 只有 force 入队的任务才越锁：管理员点「重新生成」时前端承诺会覆盖现有
        # 封面，这条任务必须真的重新出图，不能静默 succeeded。锁本身不动。
        if asset.cover_locked and not job.force:
            self._jobs.mark_succeeded(job.job_id)
            _LOGGER.info("封面已锁定，跳过自动生成 asset=%s", asset.asset_id)
            return
        plan, payload = self._cover_plan(asset)
        if plan in {COVER_SOURCE_NONE, COVER_SOURCE_VIDEO_FRAME}:
            # 视频封面由前端显示首帧，本阶段不生成、也不写 cover_error。
            self._jobs.mark_succeeded(job.job_id)
            return
        if plan == COVER_SOURCE_AI:
            cover_prompt = (asset.cover_prompt or "").strip() or prompts.cover_prompt(
                title=asset.title, summary=asset.summary, kind=asset.kind,
                grade_min=asset.grade_min, grade_max=asset.grade_max,
            )
            try:
                cover_url = generate_cover_image(
                    cover_prompt, asset.organization_id, asset.owner_user_id, self._providers,
                    gateway=self._media_gateway, call_log=self._call_log, reference=asset.asset_id,
                )
            except NoImageProviderError as exc:
                # 没有可用模型是终态：一次判失败，不进 3 次重试。
                raise EnrichmentUnavailable(NO_MODEL_MESSAGE) from exc
            # 其它 CoverGenerationError 交给上层按可重试处理（退避后重排）。
            updates: dict[str, object] = {"cover_url": cover_url, "cover_source": COVER_SOURCE_AI, "cover_prompt": cover_prompt, "cover_error": ""}
        else:
            if payload is None:  # pragma: no cover - 决策层保证不会发生
                raise CoverGenerationError("没有可用的封面素材")
            cover_url = store_cover_webp(payload)
            updates = {"cover_url": cover_url, "cover_source": plan, "cover_error": ""}
        self._catalog.apply_enrichment(asset.asset_id, asset.organization_id, **updates)
        self._jobs.mark_succeeded(job.job_id)
        self._record_audit(asset, "work.cover_regenerated" if job.force else "work.cover_generated")
        _LOGGER.info("封面生成完成 asset=%s source=%s prompt=%s", asset.asset_id, plan, (updates.get("cover_prompt") or "")[:60])

    def _cover_plan(self, asset: CreativeAsset) -> tuple[str, bytes | None]:
        """封面来源决策的**唯一**实现，返回 ``(source, 待压制的图片字节)``。

        ==================  ======================================  ============
        作品类型             条件                                    来源
        ==================  ======================================  ============
        image               preview_url / cover_url 已是图片          origin
        video               —                                       不生成
        document            pptx / docx 有内嵌大图                    doc_embed
        document(pdf) 等    其它一切                                  ai
        ==================  ======================================  ============
        """
        if asset.kind == "video":
            return COVER_SOURCE_VIDEO_FRAME, None
        if asset.kind == "image":
            for url in (asset.preview_url, asset.cover_url):
                raw = self._read_media_bytes(asset, url)
                if raw:
                    return COVER_SOURCE_ORIGIN, raw
        if asset.kind == "document":
            raw = self._document_cover_bytes(asset)
            if raw:
                return COVER_SOURCE_DOC_EMBED, raw
        return COVER_SOURCE_AI, None

    def _document_cover_bytes(self, asset: CreativeAsset) -> bytes | None:
        """从课件的内嵌图片里取封面；pdf / 无内嵌图 / 非 pp(t)x 一律 ``None``。"""
        if self._uploads is None:
            return None
        try:
            artifact = self._uploads.get(asset.asset_id, asset.organization_id)
            content = self._uploads.read(artifact)
        except (KeyError, FileNotFoundError, OSError, ValueError):
            return None
        extension = artifact.filename.rsplit(".", 1)[-1].lower() if "." in artifact.filename else ""
        if extension not in {"docx", "pptx"}:
            return None
        try:
            validate_document_upload(artifact.filename, content)
        except ValueError:
            return None
        return extract_cover_image(content, extension)

    def _read_media_bytes(self, asset: CreativeAsset, url: str) -> bytes | None:
        """把 ``preview_url`` / ``cover_url`` 读成字节。

        支持三类落点：生成的静态文件、老师手传的展示媒体（``/works/{id}/media/{slot}``）、
        以及外网 http(s) 图片。其它形态（如前端静态目录）读不到就返回 ``None``，
        由调用方退回 AI 生图。
        """
        value = (url or "").strip()
        if not value:
            return None
        extension = value.rsplit("/", 1)[-1].split("?", 1)[0].rsplit(".", 1)[-1].lower() if "." in value.rsplit("/", 1)[-1] else ""
        if value.startswith("/works/") and "/media/" in value and self._showcase_media is not None:
            slot = value.rsplit("/", 1)[-1]
            try:
                media = self._showcase_media.get(asset.asset_id, asset.organization_id, slot)
                return self._showcase_media.read(media)
            except (KeyError, FileNotFoundError, OSError, ValueError):
                return None
        if extension and extension not in IMAGE_EXTENSIONS:
            return None
        if value.startswith(("http://", "https://")):
            if "://127.0.0.1" in value or "://localhost" in value:
                return None
            return _download(value)
        filename = value.rsplit("/", 1)[-1].split("?", 1)[0]
        if "/generated-assets/" in value and filename:
            from pathlib import Path

            path = Path(os.getenv("GENERATED_ASSET_STORAGE_PATH", "var/generated-assets")) / filename
            try:
                if path.is_file():
                    return path.read_bytes()
            except OSError:
                return None
        return None

    # ------------------------------------------------------------------
    # 简介
    # ------------------------------------------------------------------
    def _process_summary(self, job: EnrichmentJob, asset: CreativeAsset) -> None:
        # 同封面：只有 force 入队的任务才越锁，锁本身保持原值。
        if asset.summary_locked and not job.force:
            self._jobs.mark_succeeded(job.job_id)
            _LOGGER.info("简介已锁定，跳过自动生成 asset=%s", asset.asset_id)
            return
        if self._model_gateway is None or not self._has_text_model(asset.organization_id):
            raise EnrichmentUnavailable("没有可用的文字生成模型")
        outline = self._outline_for(asset)
        # 网页作品没有提纲，但正文就在 asset.content 里（线上 23 件有 14KB～58MB 的
        # 真实 HTML，之前从没进过提示词）。压成摘要塞进去，模型才有真东西可写。
        page_digest = self._page_digest_for(asset)
        instruction = prompts.summary_prompt(
            title=asset.title, kind=asset.kind, prompt=asset.prompt,
            grade_min=asset.grade_min, grade_max=asset.grade_max, outline=outline,
            page_digest=page_digest,
        )
        text = ""
        last_problems: list[str] = []
        for attempt in range(2):
            try:
                generated = self._model_gateway.generate_text(asset.organization_id, instruction if attempt == 0 else _rewrite_instruction(instruction, last_problems))
                text = (generated.content or "").strip()
            except Exception as exc:  # 模型异常与文案不合格走同一条降级路径
                _LOGGER.info("简介生成失败 asset=%s：%s", asset.asset_id, exc)
                text = ""
                break
            # 正文摘要也是出处：页面里写着「积分」，简介写「有计分」不算编造。
            last_problems = prompts.summary_violations(text, prompt=asset.prompt, title=asset.title, material=page_digest)
            if not last_problems:
                break
        if text and not last_problems:
            self._catalog.apply_enrichment(asset.asset_id, asset.organization_id, summary=text, summary_source="ai")
            self._record_audit(asset, "work.summary_regenerated" if job.force else "work.summary_generated")
        else:
            keyword = clean_filename(asset.title) or asset.title
            if looks_like_filename(keyword):
                keyword = prompts.kind_noun(asset.kind)
            fallback = prompts.template_summary(kind=asset.kind, grade=asset.grade_min, keyword=keyword)
            self._catalog.apply_enrichment(asset.asset_id, asset.organization_id, summary=fallback, summary_source="template")
            _LOGGER.info("简介改写失败，已用模板句 asset=%s 原因=%s", asset.asset_id, last_problems)
        # 兜底标题的作品在这里「顺手」救一次：一件事只花一次文字模型调用，且任何异常
        # 都不许影响简介任务本身的成败。
        self._maybe_generate_title(asset)
        self._jobs.mark_succeeded(job.job_id)

    def _maybe_generate_title(self, asset: CreativeAsset) -> CreativeAsset:
        """给 ``title_source == 'fallback'`` 的作品用 AI 起一个真标题。

        兜底命名（「未命名网页作品」「作品 · 第一版」）能上墙但不好看；线上 58 件里
        有 8 件属于这一类。这里不新开 job kind、不动账本表：直接借简介任务的这次
        worker 轮次再调一次文字模型。

        硬约束：

        * 只处理 ``fallback``——``filename_clean`` / ``manual`` 的标题一个字都不许动；
        * 候选标题必须先过 :func:`prompts.title_violations`，不合格就保持原值；
        * 任何异常只记日志，绝不让简介任务失败。

        Args:
            asset: 正在处理的作品（简介已经写回）。

        Returns:
            更新后的作品；没有改动时返回入参本身。
        """
        if (asset.title_source or "") != "fallback":
            return asset
        if self._model_gateway is None:
            return asset
        try:
            instruction = prompts.title_prompt(
                kind=asset.kind,
                prompt=asset.prompt,
                grade_min=asset.grade_min,
                grade_max=asset.grade_max,
                current_title=asset.title,
            )
            generated = self._model_gateway.generate_text(asset.organization_id, instruction)
            candidate = _first_line(getattr(generated, "content", "") or "")
            problems = prompts.title_violations(candidate, kind=asset.kind)
            if problems:
                _LOGGER.info("AI 标题不合格，保持原值 asset=%s 原因=%s 候选=%s", asset.asset_id, problems, candidate[:40])
                return asset
            updated = self._catalog.apply_enrichment(asset.asset_id, asset.organization_id, title=candidate, title_source="ai")
            self._record_audit(asset, "work.title_generated")
            _LOGGER.info("AI 标题已写入 asset=%s title=%s", asset.asset_id, candidate)
            return updated
        except Exception:  # pragma: no cover - 起标题失败不影响简介
            _LOGGER.info("AI 标题生成失败 asset=%s", asset.asset_id, exc_info=True)
            return asset

    def _outline_for(self, asset: CreativeAsset) -> dict[str, object] | None:
        if asset.kind != "document" or self._uploads is None:
            return None
        try:
            artifact = self._uploads.get(asset.asset_id, asset.organization_id)
            content = self._uploads.read(artifact)
        except (KeyError, FileNotFoundError, OSError, ValueError):
            return None
        extension = artifact.filename.rsplit(".", 1)[-1].lower() if "." in artifact.filename else ""
        return extract_outline(content, extension)

    def _page_digest_for(self, asset: CreativeAsset) -> str:
        """网页作品的正文摘要；其它 kind 或空正文一律返回空串。

        只有 ``webpage`` 需要它：课件已经有提纲（由 :meth:`_outline_for` 提供），
        绘画 / 视频 / 音乐 / 故事不存 HTML 正文。

        正文可能非常大（线上最大 58MB），长度守卫放在
        :func:`prompts.page_digest` 内部的第一步（超过 2MB 只取前 2MB 再跑正则），
        这里不重复实现，避免两处阈值漂移。

        Args:
            asset: 正在处理的作品。

        Returns:
            400 字以内的单行材料，或空串。
        """
        if asset.kind != "webpage":
            return ""
        content = asset.content or ""
        if not content.strip():
            return ""
        return prompts.page_digest(content)

    # ------------------------------------------------------------------
    # 失败与审计
    # ------------------------------------------------------------------
    def _fail(self, job: EnrichmentJob, asset: CreativeAsset, message: str, *, retryable: bool = True) -> None:
        error = (message or "生成失败")[:200]
        if retryable and job.attempts < MAX_ATTEMPTS:
            self._jobs.mark_failed(job.job_id, error, retry_at=next_attempt_iso(job.attempts))
        else:
            self._jobs.mark_failed(job.job_id, error)
        if job.kind == "cover":
            # 只写 cover_error：审核态 / 创作态 / 可见性一个字都不能动。
            try:
                self._catalog.apply_enrichment(asset.asset_id, asset.organization_id, cover_error=error)
            except (KeyError, ValueError):  # pragma: no cover - 作品被并发删除
                pass
        self._record_audit(asset, "work.cover_failed" if job.kind == "cover" else "work.enrichment_failed")
        _LOGGER.warning("富化任务失败 job=%s kind=%s attempts=%s：%s", job.job_id, job.kind, job.attempts, error)

    def _record_audit(self, asset: CreativeAsset, action: str) -> None:
        if self._audit is None:
            return
        try:
            self._audit.record(
                organization_id=asset.organization_id,
                actor_id="system",
                action=action,
                target_type="creative_asset",
                target_id=asset.asset_id,
            )
        except Exception:  # pragma: no cover - 审计失败不该影响主流程
            _LOGGER.warning("审计记录失败 action=%s asset=%s", action, asset.asset_id, exc_info=True)

    # ------------------------------------------------------------------
    # 模型可用性
    # ------------------------------------------------------------------
    def _image_candidates(self, organization_id: str) -> list:
        if self._providers is None:
            return []
        try:
            return list(self._providers.resolve_candidates(organization_id, ModelCapability.IMAGE))
        except Exception:  # pragma: no cover - 注册表异常按「没有模型」处理
            return []

    def _has_text_model(self, organization_id: str) -> bool:
        if self._providers is None:
            return False
        try:
            return bool(self._providers.resolve_candidates(organization_id, ModelCapability.TEXT))
        except Exception:  # pragma: no cover
            return False


def _first_line(text: str) -> str:
    """只取第一行并去掉首尾空白。

    刻意**不做**任何修复（不剥引号、不删标点）：模型加了引号就该被校验器拦下来，
    这样「不合格」才有信息量，而不是被代码悄悄补救掉。
    """
    value = (text or "").strip()
    if not value:
        return ""
    return value.splitlines()[0].strip()


def _rewrite_instruction(instruction: str, problems: list[str]) -> str:
    return instruction + "\n上一次的回答不合格，原因：" + "；".join(problems) + "。请重写一段完全符合要求的介绍，只输出正文。"


def _download(url: str) -> bytes | None:
    import httpx

    try:
        with httpx.Client(timeout=30, follow_redirects=True, trust_env=False) as client:
            response = client.get(url)
            response.raise_for_status()
            return response.content or None
    except (httpx.HTTPError, ValueError):
        return None
