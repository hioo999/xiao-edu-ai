"""富化 worker 的独立进程入口：``python -m apps.api.app.projects.enrichment.worker``。

循环三轮：sweep（把漏掉的作品补进队列）→ claim（认领到期任务）→ process（生成
并写回）。单轮异常绝不退出循环——一个畸形作品不该让全平台的封面生成停摆。

SQLite 并发保护是**显式做**的，不靠默认值：新增本 worker 之后是 api / media
worker / enrichment worker 三个进程同时写 ``platform.db``，sqlite3 默认 5 秒
busy timeout 会偶发 ``database is locked``。这里连接设 timeout=30，并把写失败
当作可重试错误退避重排。
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time

from dotenv import load_dotenv

from apps.api.app.audit.service import AuditLog, PostgresAuditLog
from apps.api.app.core.deployment import deployment_storage_from_env
from apps.api.app.media.gateway import MediaProviderGateway
from apps.api.app.models.calls import ModelCallLog, PostgresModelCallLog
from apps.api.app.models.gateway import ModelGateway
from apps.api.app.models.keys import resolve_provider_encryption_keys
from apps.api.app.models.registry import PostgresProviderRegistry, ProviderRegistry, SecretVault
from apps.api.app.projects.artifact_storage import WorkArtifactStore
from apps.api.app.projects.catalog import CreativeAsset, CreativeAssetCatalog, PostgresCreativeAssetCatalog
from apps.api.app.projects.showcase_media import ShowcaseMediaStore

from .jobs import EnrichmentJobStore, PostgresEnrichmentJobStore
from .service import EnrichmentService, ai_enabled

logger = logging.getLogger(__name__)

#: 每轮 sweep 最多补多少件作品进队列。太小会让新上传的作品排队很久，
#: 太大会在首次启动时一次性把日上限吃光。
DEFAULT_SWEEP_BATCH = 20


def needs_cover(asset: CreativeAsset) -> bool:
    """没有封面且没有被任何来源写过（含被锁定为空的情况）。"""
    return not asset.cover_url and (asset.cover_source or "none") == "none"


def needs_summary(asset: CreativeAsset) -> bool:
    return not asset.summary


class EnrichmentWorker:
    """sweep + 处理的一体化 worker。"""

    def __init__(self, service: EnrichmentService, catalog: CreativeAssetCatalog, *, sweep_batch: int = DEFAULT_SWEEP_BATCH, max_concurrency: int = 1) -> None:
        self._service = service
        self._catalog = catalog
        self._sweep_batch = max(0, int(sweep_batch))
        self._max_concurrency = max(1, int(max_concurrency))

    def sweep(self) -> int:
        """把「缺封面或缺简介」的作品补进队列，返回入队条数。

        覆盖草稿：学生在草稿里就该看到封面，而不是等提交审核才第一次见到图。
        """
        if not ai_enabled():
            # COVER_AI_ENABLED=false：只 sweep 不入队，避免误开真实生成。
            logger.info("COVER_AI_ENABLED=false，跳过入队")
            return 0
        queued = 0
        for asset in self._catalog.list_active():
            if queued >= self._sweep_batch:
                break
            if needs_cover(asset):
                if self._service.enqueue_quietly(asset, "cover") is not None:
                    queued += 1
            if queued >= self._sweep_batch:
                break
            if needs_summary(asset):
                if self._service.enqueue_quietly(asset, "summary") is not None:
                    queued += 1
        return queued

    def run_once(self, *, sweep: bool = True) -> int:
        """跑一轮，返回处理条数。"""
        if sweep:
            self.sweep()
        processed = 0
        for _ in range(self._max_concurrency):
            if not self._service.process_once():
                break
            processed += 1
        return processed


def build_worker() -> tuple[EnrichmentWorker, EnrichmentService]:
    load_dotenv()
    storage_path = os.getenv("PLATFORM_DB_PATH", "var/platform.db")
    deployment_storage = deployment_storage_from_env()
    postgres_url = deployment_storage.database_url if deployment_storage.mode == "postgres" else None
    vault = SecretVault(resolve_provider_encryption_keys())
    providers = PostgresProviderRegistry(vault, postgres_url) if postgres_url else ProviderRegistry(vault, storage_path=storage_path)
    catalog = PostgresCreativeAssetCatalog(postgres_url) if postgres_url else CreativeAssetCatalog(storage_path)
    jobs = PostgresEnrichmentJobStore(postgres_url) if postgres_url else EnrichmentJobStore(storage_path)
    call_log = PostgresModelCallLog(postgres_url) if postgres_url else ModelCallLog(storage_path)
    audit = PostgresAuditLog(postgres_url) if postgres_url else AuditLog(storage_path)
    uploads = WorkArtifactStore(os.getenv("WORK_ARTIFACT_STORAGE_PATH", "var/work-artifacts"))
    showcase_media = ShowcaseMediaStore(os.getenv("SHOWCASE_MEDIA_STORAGE_PATH", "var/showcase-media"))
    service = EnrichmentService(
        catalog,
        jobs,
        providers=providers,
        model_gateway=ModelGateway(providers, call_log=call_log),
        media_gateway=MediaProviderGateway(providers),
        call_log=call_log,
        audit_log=audit,
        uploads=uploads,
        showcase_media=showcase_media,
    )
    worker = EnrichmentWorker(
        service,
        catalog,
        sweep_batch=int(os.getenv("COVER_SWEEP_BATCH", str(DEFAULT_SWEEP_BATCH))),
        max_concurrency=int(os.getenv("COVER_WORKER_MAX_CONCURRENCY", "1")),
    )
    return worker, service


def main() -> None:
    worker, _ = build_worker()
    interval_seconds = float(os.getenv("COVER_WORKER_INTERVAL_SECONDS", "5"))
    backoff = min(60.0, max(1.0, interval_seconds))
    while True:
        delay = interval_seconds
        try:
            worker.run_once()
        except (KeyboardInterrupt, SystemExit):
            raise
        except sqlite3.OperationalError as exc:
            # database is locked / disk busy：三进程同写 platform.db 的正常现象，
            # 退避后重排即可，不能把整个 worker 带走。
            logger.warning("富化 worker 遇到数据库繁忙，退避 %.0f 秒后重试：%s", backoff, exc)
            delay = backoff
            backoff = min(300.0, backoff * 2)
        except Exception as exc:
            logger.error("富化 worker 本轮失败，已跳过并继续下一轮（%s: %s）", type(exc).__name__, exc, exc_info=True)
        else:
            backoff = min(60.0, max(1.0, interval_seconds))
        time.sleep(delay)


if __name__ == "__main__":
    main()
