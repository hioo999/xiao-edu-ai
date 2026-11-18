"use client";

import { useEffect, useMemo, useState } from "react";

import { AdminShell } from "./components/admin-shell";
import { AdminPageLayout, AdminSection } from "./components/admin-page-layout";
import { CreativeWork, currentSession, listProviders, listReviewWorks, listStaff, listStudents, ManagedStaff, ManagedStudent, ProviderSummary } from "../../src/api-client";

/** 首页运营总览展示的四类创作能力，顺序与 AI 能力中心一致。 */
const capabilityLabels: Record<string, string> = { text: "文字模型", image: "图片模型", video: "视频模型", music: "音乐模型" };
const capabilityBadges: Record<string, string> = { text: "文", image: "图", video: "影", music: "乐" };
const kindLabels: Record<string, string> = { webpage: "网页", html: "网页", image: "图片", video: "视频", music: "音乐" };

export default function AdminHomePage() {
  const [works, setWorks] = useState<CreativeWork[]>([]);
  const [providers, setProviders] = useState<ProviderSummary[]>([]);
  const [students, setStudents] = useState<ManagedStudent[]>([]);
  const [staff, setStaff] = useState<ManagedStaff[]>([]);
  const [status, setStatus] = useState("");

  useEffect(() => {
    const session = currentSession();
    if (!session) {
      setStatus("请先登录管理员账号以读取平台真实数据。");
      return;
    }
    void listReviewWorks(session.accessToken).then(setWorks).catch(() => setStatus("作品数据暂时无法读取，请检查登录状态和服务连接。"));
    void listProviders(session.accessToken).then(setProviders).catch(() => setStatus("AI 能力状态暂时无法读取。"));
    void listStudents(session.accessToken, session.organizationId).then(setStudents).catch(() => undefined);
    void listStaff(session.accessToken, session.organizationId).then(setStaff).catch(() => undefined);
  }, []);

  const pendingWorks = useMemo(() => works.filter((item) => item.reviewState === "pending").length, [works]);
  const capabilityRows = useMemo(
    () => (["text", "image", "video", "music"] as const).map((capability) => {
      const enabled = providers.filter((provider) => provider.capability === capability && provider.enabled);
      return {
        capability,
        label: capabilityLabels[capability],
        badge: capabilityBadges[capability],
        enabledCount: enabled.length,
        model: enabled[0]?.model_id ?? "",
      };
    }),
    [providers],
  );
  const missingCapabilities = capabilityRows.filter((row) => row.enabledCount === 0);

  return (
    <AdminShell>
      <AdminPageLayout
        eyebrow="OVERVIEW"
        title="工作台"
        description="平台内容、账号与 AI 能力的当前状态。需要操作时从左侧导航进入对应模块。"
      >
        {status && <div className="admin-feedback" role="status">{status}</div>}

        <div className="admin-metrics">
          <article><span>平台作品</span><strong>{works.length}</strong><p>{pendingWorks > 0 ? `${pendingWorks} 件待处理` : "全部已处理"}</p></article>
          <article><span>学生账号</span><strong>{students.length}</strong><p>{students.filter((item) => !item.enabled).length} 个已停用</p></article>
          <article><span>老师账号</span><strong>{staff.length}</strong><p>{staff.filter((item) => !item.enabled).length} 个已停用</p></article>
          <article><span>可用 AI 能力</span><strong>{capabilityRows.filter((row) => row.enabledCount > 0).length} / 4</strong><p>{missingCapabilities.length ? `${missingCapabilities.map((row) => row.label).join("、")}待配置` : "四类能力均已就绪"}</p></article>
        </div>

        <AdminSection
          title="AI 能力运行状态"
          description="文字、图片、视频和音乐四类能力是否已有可用模型；缺少供应商时学生端会提示老师先配置。"
          toolbar={missingCapabilities.length > 0
            ? <a className="admin-primary-button" href="/admin/providers">去配置</a>
            : <a className="admin-button--quiet" href="/admin/providers">管理模型</a>}
        >
          <div className="capability-status-grid">
            {capabilityRows.map((row) => (
              <article key={row.capability}>
                <span className="capability-status__icon">{row.badge}</span>
                <strong>{row.label}</strong>
                <b className={row.enabledCount > 0 ? undefined : "is-missing"}>{row.enabledCount > 0 ? `${row.enabledCount} 个可用` : "待配置"}</b>
                <p>{row.model || "尚未配置可用模型"}</p>
                <small>{row.enabledCount > 0 ? "学生可正常创作" : "学生端会提示老师配置"}</small>
              </article>
            ))}
          </div>
        </AdminSection>

        <AdminSection
          title="最近加入的作品"
          description="管理员添加到平台的作品，可在作品库中编辑资料、发布和下架。"
          toolbar={<a className="admin-button--quiet" href="/admin/showcase">查看全部</a>}
        >
          <div className="admin-list">
            {works.slice(0, 6).map((item) => (
              <div key={item.assetId}>
                <span className="list-icon list-icon--blue">作</span>
                <p><strong>{item.title}</strong><small>{kindLabels[item.kind] ?? item.kind} · {item.ownerUserId}</small></p>
                <em style={item.reviewState === "rejected" ? { color: "var(--adm-label-2)", background: "var(--adm-gray-6)" } : item.reviewState === "pending" ? { color: "var(--adm-orange)", background: "var(--adm-orange-tint)" } : undefined}>
                  {item.reviewState === "approved" ? "已发布" : item.reviewState === "rejected" ? "已下架" : "待处理"}
                </em>
              </div>
            ))}
            {works.length === 0 && (
              <div><p><strong>还没有加入作品</strong><small>从「作品库 → 批量导入」添加第一件作品。</small></p></div>
            )}
          </div>
        </AdminSection>
      </AdminPageLayout>
    </AdminShell>
  );
}
