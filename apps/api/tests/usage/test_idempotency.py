import apps.api.app.usage.idempotency as idempotency
from apps.api.app.usage.idempotency import (
    cache_result,
    derive_idempotency_suffix,
    get_cached_result,
)


def test_derive_is_stable_and_scoped() -> None:
    a = derive_idempotency_suffix("u1", "/models/text/generate", "k1")
    assert a == derive_idempotency_suffix("u1", "/models/text/generate", "k1")
    assert a is not None and len(a) == 24
    assert derive_idempotency_suffix("u1", "/models/text/generate", "k2") != a
    assert derive_idempotency_suffix("u2", "/models/text/generate", "k1") != a
    assert derive_idempotency_suffix("u1", "/agents/dispatch", "k1") != a


def test_derive_returns_none_without_key() -> None:
    assert derive_idempotency_suffix("u1", "/p", None) is None
    assert derive_idempotency_suffix("u1", "/p", "") is None


def test_cache_roundtrip_and_expiry(monkeypatch) -> None:
    suffix = derive_idempotency_suffix("u", "/p", "k")

    monkeypatch.setattr(idempotency, "IDEMPOTENCY_TTL_SECONDS", -1)
    cache_result(suffix, {"x": 1})
    assert get_cached_result(suffix) is None  # expired immediately

    monkeypatch.setattr(idempotency, "IDEMPOTENCY_TTL_SECONDS", 600)
    cache_result(suffix, {"x": 2})
    assert get_cached_result(suffix) == {"x": 2}
