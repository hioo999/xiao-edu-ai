"""HTTP 幂等支持：生成类端点的 Idempotency-Key。

客户端可带 ``Idempotency-Key`` 头。服务端按 ``(user_id, path, key)`` 派生
稳定的 reservation 后缀，使同一逻辑请求的账本预留复用同一个 id，而不是
每次都造新 uuid（否则前端超时重试 / 双击 / 网关重放会重复扣费）。

二次保护：短时效内存结果缓存。完成后的回放若在 TTL 内直接返回首笔结果，
不再调模型、不再走账本；TTL 之外且无并发时账本层面仍保证只扣一次
（见 ``UsageLedger.reserve`` / ``finalize_amount`` 的 id 幂等语义）。

注意：当前缓存为单进程内存，多 worker 不共享。跨 worker 去重需接 Redis，
属后续增强，不在 D2 第一版范围。
"""

from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass

IDEMPOTENCY_TTL_SECONDS = 600  # 10 分钟，覆盖前端超时重试窗口


@dataclass
class _CacheEntry:
    payload: dict
    expires_at: float


_lock = threading.Lock()
_result_cache: dict[str, _CacheEntry] = {}


def derive_idempotency_suffix(user_id: str, path: str, key: str | None) -> str | None:
    """返回稳定的 24 位十六进制后缀；无 key 时返回 None（退化为随机 uuid）。"""
    if not key:
        return None
    digest = hashlib.sha256(f"{user_id}:{path}:{key}".encode("utf-8")).hexdigest()
    return digest[:24]


def get_cached_result(suffix: str | None) -> dict | None:
    if not suffix:
        return None
    with _lock:
        entry = _result_cache.get(suffix)
        if entry is None:
            return None
        if entry.expires_at < time.monotonic():
            _result_cache.pop(suffix, None)
            return None
        return entry.payload


def cache_result(suffix: str | None, payload: dict) -> None:
    if not suffix:
        return
    with _lock:
        _result_cache[suffix] = _CacheEntry(
            payload=payload,
            expires_at=time.monotonic() + IDEMPOTENCY_TTL_SECONDS,
        )
