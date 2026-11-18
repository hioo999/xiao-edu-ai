"use client";

import { useEffect, useState } from "react";

import { AdminSection } from "../admin-page-layout";
import { currentSession, listPromptPolishPolicies, PromptPolishPolicy, resetPromptPolishPolicy, savePromptPolishPolicy } from "../../../../src/api-client";

export function PromptPanel() {
  const [policies, setPolicies] = useState<PromptPolishPolicy[]>([]);
  const [status, setStatus] = useState("正在加载提示词配置…");

  async function refresh() {
    const session = currentSession();
    if (!session) return;
    setPolicies(await listPromptPolishPolicies(session.accessToken));
    setStatus("");
  }
  useEffect(() => { void refresh().catch(() => setStatus("无法读取提示词配置，请确认管理员登录状态。")); }, []);
  async function save(policy: PromptPolishPolicy) {
    const session = currentSession();
    if (!session) return;
    try { await savePromptPolishPolicy(session.accessToken, policy.capability, policy); await refresh(); setStatus(`${policy.name}已保存，学生端会立即使用新策略。`); }
    catch { setStatus("保存失败，请检查提示词内容。"); }
  }
  async function reset(policy: PromptPolishPolicy) {
    const session = currentSession();
    if (!session) return;
    try { await resetPromptPolishPolicy(session.accessToken, policy.capability); await refresh(); setStatus(`${policy.name}已恢复为课堂推荐样本。`); }
    catch { setStatus("恢复默认提示词失败，请稍后再试。"); }
  }
  return (
    <>
      {status && <div className="admin-feedback" role="status">{status}</div>}
      <AdminSection title="基础提示词模板" description={'请保留 {input} 作为用户原文插入位置。每张卡片独立保存，保存后会影响对应能力的后续调用。'}>
        <div style={{ display: "grid", gap: 14 }}>
          {policies.map((policy) => (
            <article key={policy.capability} className="admin-form-panel">
              <header className="admin-form-panel__head">
                <div>
                  <p className="admin-eyebrow">{policy.capability.toUpperCase()}</p>
                  <b>{policy.name}</b>
                </div>
                <span className={policy.enabled ? "status-chip status-chip--good" : "status-chip status-chip--muted"}>{policy.enabled ? "已启用" : "已停用"}</span>
              </header>
              <div className="admin-field-grid">
                <label className="admin-field admin-field--wide">
                  <span>提示词模板</span>
                  <small className="admin-field__hint">告诉模型如何处理学生输入，支持多段文字和换行。</small>
                  <textarea aria-label={`${policy.name}提示词模板`} value={policy.instruction} onChange={(event) => setPolicies((items) => items.map((item) => item.capability === policy.capability ? { ...item, instruction: event.target.value } : item))} rows={12} />
                </label>
              </div>
              <label className="admin-checkbox-row">
                <input type="checkbox" checked={policy.enabled} onChange={(event) => setPolicies((items) => items.map((item) => item.capability === policy.capability ? { ...item, enabled: event.target.checked } : item))} /> 启用此提示词模板
              </label>
              <div className="admin-inline-actions">
                <button type="button" className="admin-primary-button" onClick={() => void save(policy)}>保存模板</button>
                <button type="button" className="admin-secondary-button" onClick={() => void reset(policy)}>恢复默认</button>
              </div>
            </article>
          ))}
        </div>
      </AdminSection>
    </>
  );
}
