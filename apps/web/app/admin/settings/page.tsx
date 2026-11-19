"use client";

import { FormEvent, useEffect, useState } from "react";

import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { ConfirmDialog, Tabs, useAdminToast } from "../components/admin-ui-kit";
import { PromptPanel } from "../components/panels/polish-panel";
import { currentSession, getOrganizationSettings, OrganizationSettings, revokeOrganizationSessions, saveOrganizationSettings } from "../../../src/api-client";

/**
 * 加载完成前 ``settings`` 是 ``null``，表单不渲染。
 *
 * 这里原先用 ``useState(defaults)`` 起手：弱网点下 GET 失败，管理员看到的是硬编码
 * 默认值（平台名、4 列 2 行、5 秒视频），一点「保存」就把线上真实配置覆盖成默认值。
 * 用 null 表示「还没读到」，保存路径天然拿不到数据，改由类型系统兜住。
 */
export default function SettingsPage() {
  const [tab, setTab] = useState<"basic" | "prompts">("basic");
  useEffect(() => {
    const requested = new URLSearchParams(window.location.search).get("tab");
    if (requested && ["basic", "prompts"].includes(requested)) setTab(requested as "basic" | "prompts");
  }, []);
  const [settings, setSettings] = useState<OrganizationSettings | null>(null);
  const [status, setStatus] = useState("");
  const [revoking, setRevoking] = useState(false);
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  const toast = useAdminToast();

  async function load() {
    const session = currentSession();
    if (!session) return;
    setStatus("");
    try {
      setSettings(await getOrganizationSettings(session.accessToken));
    } catch (error) { setStatus(error instanceof Error ? error.message : "无法读取系统设置。"); }
  }

  useEffect(() => { void load(); }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const session = currentSession();
    if (!session) return setStatus("请先登录管理员账号。");
    if (!settings) return setStatus("配置还没读出来，先点「重新读取」再保存。");
    try {
      setSettings(await saveOrganizationSettings(session.accessToken, settings));
      setStatus("");
      toast.show("系统设置已保存");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "保存失败。");
    }
  }

  async function revokeSessions() {
    const session = currentSession();
    if (!session) return;
    setRevoking(true);
    try {
      const revoked = await revokeOrganizationSessions(session.accessToken);
      toast.show(`已强制下线 ${revoked} 个其他登录会话`);
      setConfirmRevoke(false);
    } catch {
      toast.show("强制下线失败", "error");
    } finally {
      setRevoking(false);
    }
  }

  return (
    <>
      <AdminPageLayout eyebrow="PLATFORM SETTINGS" title="系统" description="平台显示、学生端入口、会话安全与 AI 提示词模板。">
        <Tabs<"basic" | "prompts">
          tabs={[{ value: "basic", label: "基础设置" }, { value: "prompts", label: "提示词模板" }]}
          value={tab}
          onChange={setTab}
        />

        {status && <div className="admin-feedback" role="status">{status}</div>}

        {tab === "prompts" && <div className="admin-embedded"><PromptPanel /></div>}

        {tab === "basic" && <>
          <AdminSection title="平台基础设置" description="这些配置会影响学生端入口、视频生成时长和平台提示。" toolbar={!settings ? <button className="admin-secondary-button" type="button" onClick={() => void load()}>重新读取</button> : undefined}>
            {settings ? (
              <form className="settings-form" onSubmit={submit}>
                <label>平台显示名称<input value={settings.displayName} onChange={(event) => setSettings({ ...settings, displayName: event.target.value })} required /></label>
                <label>学生视频生成时长<select value={settings.videoDurationSeconds} onChange={(event) => setSettings({ ...settings, videoDurationSeconds: Number(event.target.value) as 5 | 10 })}><option value={5}>5 秒</option><option value={10}>10 秒</option></select></label>
                <label className="admin-wide-field">维护提示<textarea value={settings.maintenanceMessage} onChange={(event) => setSettings({ ...settings, maintenanceMessage: event.target.value })} placeholder="仅在维护时向学生展示" /></label>
                <label className="admin-checkbox-row admin-wide-field"><input type="checkbox" checked={settings.studentHomeEnabled} onChange={(event) => setSettings({ ...settings, studentHomeEnabled: event.target.checked })} /> 允许学生进入创作大厅</label>
                <div className="admin-wide-field"><button className="admin-primary-button" type="submit">保存系统设置</button></div>
              </form>
            ) : (
              <div className="admin-feedback admin-feedback--danger" role="alert">还没读到当前配置，表单暂不可编辑，避免把默认值写回线上。点右上角「重新读取」重试。</div>
            )}
          </AdminSection>

          <AdminSection
            title="会话安全"
            description="账号停用、密码重置和有效期结束会自动失效；发生异常时可立即让其他账号重新登录。"
            toolbar={<button type="button" className="admin-secondary-button" onClick={() => setConfirmRevoke(true)}>强制其他账号下线</button>}
          >
            <p className="admin-section__note">执行强制下线后，本机构其他账号需要重新登录。</p>
          </AdminSection>
        </>}
      </AdminPageLayout>

      <ConfirmDialog
        open={confirmRevoke}
        title="强制其他账号下线？"
        description="本机构所有其他已登录账号会立即失效并要求重新登录。"
        confirmText="确认下线"
        destructive
        pending={revoking}
        onConfirm={() => void revokeSessions()}
        onCancel={() => setConfirmRevoke(false)}
      />
      {toast.node}
    </>
  );
}
