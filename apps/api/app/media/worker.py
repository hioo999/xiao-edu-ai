from __future__ import annotations

import logging
import os
import time

from cryptography.fernet import Fernet
from dotenv import load_dotenv
import httpx

from apps.api.app.core.deployment import deployment_storage_from_env
from apps.api.app.core.observability import configure_structured_logging
from apps.api.app.models.keys import resolve_provider_encryption_keys
from apps.api.app.models.registry import ModelCapability, PostgresProviderRegistry, ProviderRegistry, SecretVault
from apps.api.app.models.calls import ModelCallLog, PostgresModelCallLog
from apps.api.app.projects.catalog import CreativeAssetCatalog, PostgresCreativeAssetCatalog
from apps.api.app.usage.service import PostgresUsageLedger, UsageLedger

from .account_gate import ACTIVE, INACTIVE, MediaOwnerGate
from .gateway import MediaProviderGateway
from .jobs import CLAIMABLE_STATES, JobState, MediaJob, MediaJobLedger, PostgresMediaJobLedger
from .queue import MediaJobQueue, build_media_job_queue
from .storage import AssetStore, build_asset_store


logger = logging.getLogger(__name__)

MEDIA_LABELS = {"image": "AI 绘画", "music": "AI 音乐", "video": "AI 视频", "voice": "AI 配音"}


class MediaGenerationWorker:
    def __init__(self, ledger: MediaJobLedger, providers: ProviderRegistry, assets: CreativeAssetCatalog, gateway: MediaProviderGateway, usage: UsageLedger | None = None, asset_store: AssetStore | None = None, call_log: ModelCallLog | None = None, queue: MediaJobQueue | None = None, owner_gate: MediaOwnerGate | None = None) -> None:
        self._ledger = ledger
        self._providers = providers
        self._assets = assets
        self._gateway = gateway
        self._usage = usage
        self._asset_store = asset_store
        self._call_log = call_log
        self._queue = queue
        self._owner_gate = owner_gate
        self._max_attempts = max(1, int(os.getenv("MEDIA_WORKER_MAX_ATTEMPTS", "3")))
        self._task_timeout_seconds = max(1, int(os.getenv("MEDIA_WORKER_TASK_TIMEOUT_SECONDS", "900")))
        self._max_concurrency = max(1, int(os.getenv("MEDIA_WORKER_MAX_CONCURRENCY", "1")))

    def process_once(self) -> int:
        heartbeat = getattr(self._queue, "heartbeat", None)
        if callable(heartbeat):
            heartbeat()
        processed = 0
        recover_stale = getattr(self._ledger, "recover_stale_running", None)
        if callable(recover_stale):
            for job_id in recover_stale(self._task_timeout_seconds):
                try:
                    self._fail(self._ledger.get(job_id), "worker heartbeat timeout")
                except KeyError:
                    continue
        jobs = self._ledger.list_pending()
        if self._queue:
            queued_job_id = self._queue.dequeue()
            if queued_job_id:
                try:
                    queued_job = self._ledger.get(queued_job_id)
                except KeyError:
                    queued_job = None
                if queued_job and all(job.job_id != queued_job.job_id for job in jobs):
                    jobs.insert(0, queued_job)
        jobs = self._cancel_unusable_owners(jobs)
        for job in jobs[: self._max_concurrency]:
            try:
                if job.state in CLAIMABLE_STATES:
                    self._submit(job)
                elif job.external_task_id:
                    self._poll(job)
                processed += 1
            except (LookupError, ValueError, OSError, httpx.HTTPError) as exc:
                if str(exc) == "only queued jobs can start":
                    continue
                self._fail(job, str(exc))
        return processed

    def _cancel_unusable_owners(self, jobs: list[MediaJob]) -> list[MediaJob]:
        """Drop queued jobs whose owner can no longer sign in.

        Only ``QUEUED`` jobs are touched. A ``RUNNING`` job has already been
        handed to a provider: that money is spent, so cutting it off now would
        waste the spend *and* still leave the student without the work. It is
        allowed to finish and land in their library — if the account comes back
        (re-enabled, renewed, handed over), the work is waiting there.

        A gate that raises means "we do not know", never "everybody is banned":
        one database hiccup must not sweep the whole queue.
        """
        if self._owner_gate is None:
            return jobs
        queued = [job for job in jobs if job.state in CLAIMABLE_STATES]
        if not queued:
            return jobs
        try:
            verdicts = self._owner_gate.verdicts([job.owner_user_id for job in queued])
        except Exception:
            logger.warning("账号状态查不出结果，本轮照常执行，不取消任何任务", exc_info=True)
            return jobs
        cancelled: set[str] = set()
        for job in queued:
            status, reason = verdicts.get(job.owner_user_id, (ACTIVE, ""))
            if status != INACTIVE:
                continue
            if self._cancel_before_start(job, reason):
                cancelled.add(job.job_id)
        return [job for job in jobs if job.job_id not in cancelled]

    def _cancel_before_start(self, job: MediaJob, reason: str) -> bool:
        """Cancel a job that never reached a provider and give the credits back.

        用 ``cancel`` 而不是 ``fail_after_queue``：积分照样退，但状态落在 CANCELLED，
        教师那边看到的是「已取消」而不是「失败」——后者会让人以为系统坏了。
        """
        try:
            self._ledger.cancel(job.job_id, reason)
        except (KeyError, ValueError):
            # 另一个 worker 已经把它 start 了，或者状态已被改走；交给正常流程。
            return False
        if self._usage:
            self._usage.release(job.job_id)
            self._usage.release(f"{job.job_id}-credits")
        logger.info("账号不可用，已取消排队任务 %s：%s", job.job_id, reason)
        return True

    def _submit(self, job: MediaJob) -> None:
        capability = {"image": ModelCapability.IMAGE, "video": ModelCapability.VIDEO, "music": ModelCapability.MUSIC, "voice": ModelCapability.TEXT_TO_SPEECH}[job.kind]
        candidates = self._providers.resolve_candidates(job.organization_id, capability)
        if not candidates:
            raise LookupError(f"没有可用的{MEDIA_LABELS.get(job.kind, '创作')}生成模型，请老师先在后台配置模型供应商")
        self._ledger.start(job.job_id)
        last_error: Exception | None = None
        for provider in candidates:
            self._ledger.assign_provider(job.job_id, provider.provider_id)
            try:
                result = self._gateway.submit(provider, self._ledger.get(job.job_id))
                self._apply_result(job.job_id, result)
                if self._call_log:
                    # reference 用任务号：与 usage_entries 里 job-<id> / job-<id>-credits 对得上。
                    self._call_log.record(job.organization_id, provider.provider_id, job.kind, "succeeded", model_id=getattr(provider, "model_id", "") or "", reference=job.job_id)
                return
            except (ValueError, OSError, httpx.HTTPError) as exc:
                if self._call_log:
                    self._call_log.record(job.organization_id, provider.provider_id, job.kind, "failed", model_id=getattr(provider, "model_id", "") or "", reference=job.job_id)
                last_error = exc
        raise ValueError("全部模型供应商都不可用，请稍后重试或联系老师") from last_error

    def _poll(self, job: MediaJob) -> None:
        if not job.provider_id:
            raise ValueError("media job has no selected provider")
        result = self._gateway.poll(self._providers.provider(job.provider_id), job.external_task_id or "")
        self._apply_result(job.job_id, result)

    def _apply_result(self, job_id: str, result) -> None:
        if result.external_task_id:
            self._ledger.set_external_task(job_id, result.external_task_id)
            self._ledger.update_progress(job_id, 30)
            return
        if not result.preview_url:
            raise ValueError("provider returned no playable media URL")
        job = self._ledger.get(job_id)
        lyrics = result.lyrics or job.lyrics
        self._ledger.set_media_metadata(job_id, lyrics=lyrics, duration_seconds=result.duration_seconds)
        preview_url = result.preview_url
        if self._asset_store is not None:
            preview_url = self._asset_store.persist(job_id, preview_url)
        asset_kind = "text" if job.kind == "voice" else job.kind
        asset = self._assets.create(
            project_id=job.project_id or f"{job.kind}-{job.owner_user_id}",
            organization_id=job.organization_id,
            owner_user_id=job.owner_user_id,
            kind=asset_kind,
            title=job.title or f"{job.kind} 创作作品",
            preview_url=preview_url,
            prompt=job.prompt,
            lyrics=lyrics,
            duration_seconds=result.duration_seconds,
            content=job.prompt if job.kind == "music" else "",
            # 图/音/视频作品的产出点，来源同样是学生自建。
            origin="student",
            origin_ref="",
        )
        self._ledger.succeed(job_id, asset_id=asset.asset_id)
        if self._usage:
            self._usage.finalize(job_id)
            self._usage.finalize(f"{job_id}-credits")

    def _fail(self, job: MediaJob, error: str) -> None:
        current = self._ledger.get(job.job_id)
        was_running = current.state is JobState.RUNNING
        if current.state in CLAIMABLE_STATES:
            self._ledger.fail_after_queue(job.job_id, error)
        elif current.state is JobState.RUNNING:
            self._ledger.fail(job.job_id, error)
        elif current.state is not JobState.FAILED:
            return
        failed = self._ledger.get(job.job_id)
        if (was_running or failed.error == "worker heartbeat timeout") and failed.attempts < self._max_attempts:
            delay_seconds = min(300, 2 ** max(0, failed.attempts - 1))
            self._ledger.retry(job.job_id, delay_seconds=delay_seconds)
            if self._queue:
                self._queue.enqueue(job.job_id)
            return
        if self._queue:
            self._queue.dead_letter(job.job_id, error)
        if self._usage:
            self._usage.release(job.job_id)
            self._usage.release(f"{job.job_id}-credits")


def build_worker() -> MediaGenerationWorker:
    load_dotenv()
    storage_path = os.getenv("PLATFORM_DB_PATH", "var/platform.db")
    deployment_storage = deployment_storage_from_env()
    encryption_key = os.getenv("PROVIDER_ENCRYPTION_KEY")
    if not encryption_key and not os.path.exists(f"{storage_path}.provider-key"):
        raise RuntimeError("PROVIDER_ENCRYPTION_KEY is required to run the media worker")
    postgres_url = deployment_storage.database_url if deployment_storage.mode == "postgres" else None
    # Same key ring as the API: a provider sealed by either key stays usable.
    vault = SecretVault(resolve_provider_encryption_keys())
    providers = PostgresProviderRegistry(vault, postgres_url) if postgres_url else ProviderRegistry(vault, storage_path=storage_path)
    ledger = PostgresMediaJobLedger(postgres_url) if postgres_url else MediaJobLedger(storage_path)
    return MediaGenerationWorker(
        ledger,
        providers,
        PostgresCreativeAssetCatalog(postgres_url) if postgres_url else CreativeAssetCatalog(storage_path),
        MediaProviderGateway(providers),
        PostgresUsageLedger(postgres_url) if postgres_url else UsageLedger({}, storage_path),
        asset_store=build_asset_store(),
        call_log=PostgresModelCallLog(postgres_url) if postgres_url else ModelCallLog(storage_path),
        queue=build_media_job_queue(ledger),
        # 账号停用/到期后，排队中的任务必须停下并退积分 —— 判定放在 worker，
        # 因为它是唯一真正执行任务的进程，也是唯一在「提交之前」拦得住的地方。
        owner_gate=MediaOwnerGate(database_url=postgres_url) if postgres_url else MediaOwnerGate(storage_path=storage_path),
    )


def main() -> None:
    # 不配日志的话，worker 容器 ``docker logs`` 是空的：root 没有 handler，
    # INFO 全丢，只有 WARNING 以上走 lastResort 打到 stderr。于是「账号停用后
    # 取消了哪条任务」「这轮为什么失败」在生产上查不到任何痕迹 —— 这条链路
    # 恰是最需要事后对账的那类。与 API 用同一套 JSON 格式，CLS 可直接检索。
    configure_structured_logging()
    worker = build_worker()
    interval_seconds = float(os.getenv("MEDIA_WORKER_INTERVAL_SECONDS", "3"))
    while True:
        try:
            worker.process_once()
        except (KeyboardInterrupt, SystemExit):
            # Ctrl-C / a deliberate exit must still stop the process.
            raise
        except Exception as exc:
            # process_once() only catches LookupError/ValueError/OSError/httpx.HTTPError.
            # Anything else escaping a tick used to kill the loop for good, leaving
            # every QUEUED job and its credit reservation stuck with no owner.
            # Log it and keep the loop alive; nothing is retried or released here,
            # just the next tick. The sleep below stays in place so repeated
            # failures cannot turn into a tight, unthrottled spin.
            logger.error(
                "媒体 worker 本轮处理失败，已跳过并继续下一轮（%s: %s）",
                type(exc).__name__,
                exc,
                exc_info=True,
            )
        time.sleep(interval_seconds)


if __name__ == "__main__":
    main()
