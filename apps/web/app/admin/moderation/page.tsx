"use client";

import { useEffect, useState } from "react";

import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { Tabs } from "../components/admin-ui-kit";
import { AuditPanel } from "../components/panels/audit-panel";
import { checkModerationContent, currentSession, getModerationPolicy, saveModerationPolicy } from "../../../src/api-client";

export default function ModerationAdminPage() {
  const [tab, setTab] = useState<"policy" | "audit">("policy");
  useEffect(() => {
    const requested = new URLSearchParams(window.location.search).get("tab");
    if (requested && ["policy", "audit"].includes(requested)) setTab(requested as "policy" | "audit");
  }, []);
  /**
   * ``null`` = 策略还没读到。原先 ``enabled`` 初值是 true、``terms`` 是空串，
   * 读取失败时点「保存策略」等于把审核开着但黑名单清空——静默放行。
   */
  const [policy, setPolicy] = useState<{ enabled: boolean; terms: string } | null>(null);
  const [testContent, setTestContent] = useState("");
  const [testMode, setTestMode] = useState("classroom");
  const [testResult, setTestResult] = useState("");
  const [status, setStatus] = useState("");

  async function load() {
    const session = currentSession();
    if (!session) return;
    setStatus("");
    try {
      const loaded = await getModerationPolicy(session.accessToken);
      setPolicy({ enabled: loaded.enabled, terms: loaded.blockedTerms.join("\n") });
    } catch { setStatus("暂时无法读取安全审核策略，策略暂不可编辑。"); }
  }

  useEffect(() => { void load(); }, []);

  async function save() {
    const session = currentSession();
    if (!session) return setStatus("请先登录管理员账号。");
    if (!policy) return setStatus("策略还没读出来，先点「重新读取」再保存。");
    const blockedTerms = policy.terms.split("\n").map((term) => term.trim()).filter(Boolean);
    const blocking = policy.enabled && blockedTerms.length === 0;
    if (blocking) return setStatus("审核已启用但黑名单是空的，这样等于不拦任何内容；请先补充敏感词，或明确选择暂停审核。");
    try {
      const saved = await saveModerationPolicy(session.accessToken, { enabled: policy.enabled, blockedTerms });
      setPolicy({ enabled: saved.enabled, terms: saved.blockedTerms.join("\n") });
      setStatus("安全审核策略已保存。");
    } catch {
      setStatus("保存安全审核策略失败。");
    }
  }

  async function test() {
    const session = currentSession();
    if (!session || !testContent.trim()) return setTestResult("请输入需要检测的内容。");
    try {
      const result = await checkModerationContent(session.accessToken, testContent, testMode);
      setTestResult(result.decision === "allowed" ? "检测通过：内容允许发布。" : "已拦截：内容命中安全策略。");
    } catch (error) {
      setTestResult(`检测失败：${error instanceof Error ? error.message : "内容安全服务暂时不可用，请稍后重试。"}`);
    }
  }

  return (
    <>
      <AdminPageLayout eyebrow="CONTENT SAFETY" title="内容安全" description="配置敏感词黑名单与审核开关，在线验证拦截效果，并查看管理员操作审计。">
        <Tabs<"policy" | "audit">
          tabs={[{ value: "policy", label: "策略与检测" }, { value: "audit", label: "审计日志" }]}
          value={tab}
          onChange={setTab}
        />

        {tab === "audit" && <div className="admin-embedded"><AuditPanel /></div>}

        {tab === "policy" && <>
        <AdminSection title="审核策略" description="命中黑名单的内容会在生成前被拦截。" toolbar={policy ? <span className={`status-chip ${policy.enabled ? "status-chip--good" : "status-chip--muted"}`}>{policy.enabled ? "● 审核已启用" : "○ 审核已暂停"}</span> : <button className="admin-button--quiet" type="button" onClick={() => void load()}>重新读取</button>}>
          {policy ? (
            <div className="settings-form">
              <label>审核开关<select value={policy.enabled ? "yes" : "no"} onChange={(event) => setPolicy({ ...policy, enabled: event.target.value === "yes" })}><option value="yes">启用审核</option><option value="no">暂停审核</option></select></label>
              <label className="admin-wide-field">敏感词黑名单（每行一个）<textarea value={policy.terms} onChange={(event) => setPolicy({ ...policy, terms: event.target.value })} placeholder={"危险词\n辱骂词"} rows={8} /></label>
              <button className="admin-primary-button" type="button" onClick={() => void save()}>保存策略</button>
            </div>
          ) : (
            <div className="admin-feedback admin-feedback--danger" role="alert">还没读到当前策略，暂不可编辑，避免把「审核开 + 黑名单空」写回线上。点右上角「重新读取」重试。</div>
          )}
          {status && <div className="admin-feedback">{status}</div>}
          <p className="admin-section__note">这条策略是平台级单例，不分机构：在这里改了，全平台所有机构的生成都会被同一套黑名单约束。</p>
        </AdminSection>

        <AdminSection title="内容检测" description="输入一段内容，验证当前策略是否会拦截。">
          <div className="settings-form">
            <label className="admin-wide-field">检测内容<textarea value={testContent} onChange={(event) => setTestContent(event.target.value)} placeholder="输入学生可能提交的提示词或正文" /></label>
            <label>检测模式<select value={testMode} onChange={(event) => setTestMode(event.target.value)}><option value="classroom">课堂模式</option><option value="free_creation">自由创作</option></select></label>
            <button className="admin-primary-button" type="button" onClick={() => void test()}>开始检测</button>
          </div>
          {testResult && <div className={`admin-feedback ${testResult.startsWith("已拦截") || testResult.startsWith("检测失败") ? "admin-feedback--danger" : ""}`} role="status">{testResult}</div>}
        </AdminSection>
        </>}
      </AdminPageLayout>
    </>
  );
}
