"""调用级成本归因：model_id / 输入输出 token / reference 关联号，以及老库补列。

背景：`model_calls` 原本只有 5 列（机构、供应商、能力、结果、时间），报表只能回答
「谁跑了几次」，回答不了「哪笔扣费对应哪个模型、花了多少 token」。`reference` 与
积分账本的 `usage_entries.reference` 取同一个值，两张表这才对得上。
"""

from __future__ import annotations

import sqlite3

import httpx
import pytest

from cryptography.fernet import Fernet

from apps.api.app.models.calls import ModelCallLog
from apps.api.app.models.gateway import ModelGateway
from apps.api.app.models.registry import ModelCapability, ModelProvider, ProviderRegistry, SecretVault


def registry_with(provider: ModelProvider) -> ProviderRegistry:
    registry = ProviderRegistry(SecretVault(Fernet.generate_key()))
    registry.register(provider)
    return registry


def text_provider(**overrides: object) -> ModelProvider:
    fields: dict[str, object] = {
        "provider_id": "deepseek-primary",
        "organization_id": "org-001",
        "capability": ModelCapability.TEXT,
        "region": "domestic",
        "priority": 1,
        "api_key": "private-deepseek-key",
        "provider_kind": "deepseek",
        "model_id": "deepseek-v4-flash",
    }
    fields.update(overrides)
    return ModelProvider(**fields)


def test_legacy_five_column_table_gains_cost_columns_and_keeps_old_rows(tmp_path) -> None:
    database = tmp_path / "platform.db"
    with sqlite3.connect(database) as connection:
        connection.execute("create table model_calls (organization_id text not null, provider_id text not null, capability text not null, outcome text not null, created_at text not null)")
        connection.execute("insert into model_calls values ('org-001', 'provider-legacy', 'text', 'succeeded', '2026-01-01T00:00:00+00:00')")

    log = ModelCallLog(database)
    legacy = log.recent("org-001")

    assert len(legacy) == 1
    assert legacy[0].provider_id == "provider-legacy"
    # 老行拿到默认值而不是 null：读侧不必到处判空。
    assert (legacy[0].model_id, legacy[0].input_tokens, legacy[0].output_tokens, legacy[0].reference) == ("", 0, 0, "")

    log.record("org-001", "provider-legacy", "text", "succeeded", model_id="deepseek-v4-flash", input_tokens=1200, output_tokens=340, reference="job-abc")

    rows = log.recent("org-001")
    assert len(rows) == 2
    newest = rows[0]
    assert (newest.model_id, newest.input_tokens, newest.output_tokens, newest.reference) == ("deepseek-v4-flash", 1200, 340, "job-abc")


def test_summary_groups_by_model_and_sums_tokens(tmp_path) -> None:
    log = ModelCallLog(tmp_path / "platform.db")
    log.record("org-001", "deepseek-primary", "text", "succeeded", model_id="deepseek-v4-flash", input_tokens=100, output_tokens=20)
    log.record("org-001", "deepseek-primary", "text", "succeeded", model_id="deepseek-v4-flash", input_tokens=300, output_tokens=40)
    log.record("org-001", "deepseek-primary", "text", "succeeded", model_id="deepseek-reasoner", input_tokens=900, output_tokens=500)
    log.record("org-001", "deepseek-primary", "text", "failed", model_id="deepseek-v4-flash")

    summary = {(row["modelId"], row["outcome"]): row for row in log.summary("org-001")}

    flash = summary[("deepseek-v4-flash", "succeeded")]
    assert (flash["count"], flash["inputTokens"], flash["outputTokens"]) == (2, 400, 60)
    reasoner = summary[("deepseek-reasoner", "succeeded")]
    assert (reasoner["count"], reasoner["inputTokens"], reasoner["outputTokens"]) == (1, 900, 500)
    assert summary[("deepseek-v4-flash", "failed")]["count"] == 1


def test_recent_filters_by_reference_on_both_backends(tmp_path) -> None:
    for log in (ModelCallLog(tmp_path / "platform.db"), ModelCallLog()):
        log.record("org-001", "deepseek-primary", "text", "succeeded", model_id="deepseek-v4-flash", reference="job-1")
        log.record("org-001", "deepseek-primary", "text", "succeeded", model_id="deepseek-v4-flash", reference="job-2")
        log.record("org-001", "deepseek-primary", "text", "failed", model_id="deepseek-v4-flash", reference="job-1")

        hits = log.recent("org-001", reference="job-1")

        assert len(hits) == 2
        assert {call.reference for call in hits} == {"job-1"}


def test_gateway_records_model_tokens_and_reference_without_a_credit_meter(tmp_path) -> None:
    """老师/管理员发起的生成不经过学生积分表，也必须留下 token。

    旧实现在没有计费表时把 token 写死成 0，报表就会漏掉所有非学生流量 ——
    这里钉住「没有 meter 也要取供应商 usage」。
    """
    log = ModelCallLog(tmp_path / "platform.db")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "你好"}}], "usage": {"prompt_tokens": 88, "completion_tokens": 12}})

    gateway = ModelGateway(registry_with(text_provider()), httpx.Client(transport=httpx.MockTransport(handler)), call_log=log)

    generated = gateway.generate_text("org-001", "讲个故事", reference="asset-777")

    assert (generated.input_tokens, generated.output_tokens) == (88, 12)
    call = log.recent("org-001")[0]
    assert call.model_id == "deepseek-v4-flash"
    assert (call.input_tokens, call.output_tokens) == (88, 12)
    assert call.reference == "asset-777"


def test_gateway_falls_back_to_byte_estimate_when_provider_omits_usage(tmp_path) -> None:
    log = ModelCallLog(tmp_path / "platform.db")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "一二三"}}]})

    gateway = ModelGateway(registry_with(text_provider()), httpx.Client(transport=httpx.MockTransport(handler)), call_log=log)

    gateway.generate_text("org-001", "abcd")

    call = log.recent("org-001")[0]
    assert (call.input_tokens, call.output_tokens) == (4, 9)


def test_failed_call_keeps_model_and_reference_but_no_tokens(tmp_path) -> None:
    log = ModelCallLog(tmp_path / "platform.db")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    gateway = ModelGateway(registry_with(text_provider()), httpx.Client(transport=httpx.MockTransport(handler)), call_log=log)

    with pytest.raises(ValueError):
        gateway.generate_text("org-001", "x", reference="job-9")

    call = log.recent("org-001")[0]
    assert call.outcome == "failed"
    assert call.model_id == "deepseek-v4-flash"
    assert call.reference == "job-9"
    assert (call.input_tokens, call.output_tokens) == (0, 0)
