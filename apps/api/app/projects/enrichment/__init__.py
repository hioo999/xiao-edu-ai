"""富化（enrichment）子系统：自动为作品生成封面与简介。

模块职责：

* :mod:`.jobs` —— 任务账本（SQLite / PostgreSQL 双实现）
* :mod:`.prompts` —— 提示词拼装与简介文案校验
* :mod:`.service` —— 编排：封面来源决策、生成、写回、失败退避
* :mod:`.worker` —— 独立进程入口，sweep + 处理到期任务
"""

from __future__ import annotations

from .jobs import (
    EnrichmentJob,
    EnrichmentJobStore,
    PostgresEnrichmentJobStore,
    retry_delay_seconds,
)
from .service import (
    DailyLimitError,
    EnrichmentRejected,
    EnrichmentService,
    LockedError,
    NoModelError,
    PerAssetLimitError,
)

__all__ = [
    "DailyLimitError",
    "EnrichmentJob",
    "EnrichmentJobStore",
    "EnrichmentRejected",
    "EnrichmentService",
    "LockedError",
    "NoModelError",
    "PerAssetLimitError",
    "PostgresEnrichmentJobStore",
    "retry_delay_seconds",
]
