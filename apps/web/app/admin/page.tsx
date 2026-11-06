"use client";

import { useEffect, useMemo, useState } from "react";

import { AdminShell } from "./components/admin-shell";
import { AdminPageLayout, AdminSection } from "./components/admin-page-layout";
import { CreativeWork, currentSession, listProviders, listReviewWorks, ProviderSummary } from "../../src/api-client";

/** 首页运营总览展示的四类创作能力，顺序与 AI 能力中心一致。 */
const capabilityLabels: Record<string, string> = { text: "文字模型", image: "图片模型", video: "视频模型", music: "音乐模型" };
const capabilityBadges: Record<string, string> = { text: "文", image: "图", video: "影", music: "乐" };

export default function AdminHomePage() {
  const [works, setWorks] = useState<CreativeWork[]>([]);
  const [providers, setProviders] = useState<ProviderSummary[]>([]);
  const [status, setStatus] = useState("");

  useEffect(() => {
    const session = currentSession();
    if (!session) {
      setStatus("请先登录管理员账号以读取平台真实数据。");
      return;
    }
    void listReviewWorks(session.accessToken).then(setWorks).catch(() => setStatus("作品数据暂时无法读取，请检查登录状态和服务连接。"));
    void listProviders(session.accessToken).then(setProviders).catch(() => setStatus("AI 能力状态暂时无法读取，请检查登录状态和服务连接。"));
  }, []);

  const pendingWorks = useMemo(() => works.filter((item) => item.reviewState === "pending").length, [works]);
  const actions = [
    { label: "批量分发账号", count: 0, href: "/admin/organizations", tone: "ready" },
    { label: "添加作品", count: works.length, href: "/admin/showcase", tone: "ready" },
    { label: "上传课件", count: 0, href: "/admin/courses", tone: "ready" },
  ];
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

  return (
    <AdminShell>
      <AdminPageLayout
        eyebrow="XINGYA ADMIN"
        title="平台运营总览"
        description="集中处理账号分发、作品加入和课件上传，并随时确认四类 AI 能力是否可用。"
        actions={<><a href="/admin/providers">配置 AI 能力</a><a className="admin-button--quiet" href="/admin/showcase">添加作品</a></>}
      >
        {status && <div className="admin-feedback" role="status">{status}</div>}
        <div className="admin-metrics">
          <article><span>平台作品</span><strong>{works.length}</strong><p>管理员已加入的平台作品</p></article>
          <article><span>待处理作品</span><strong>{pendingWorks}</strong><p>需要确认展示状态</p></article>
          <article><span>课件入口</span><strong>上传</strong><p>上传后分类并分发</p></article>
          <article><span>账号入口</span><strong>分发</strong><p>批量创建学生和老师账号</p></article>
        </div>
        <AdminSection
          title="AI 能力运行状态"
          description="文字、图片、视频和音乐四类能力是否已有可用模型；缺少供应商时学生端会提示老师先配置。"
          toolbar={<a href="/admin/providers">配置 AI 能力</a>}
        >
          <div className="capability-status-grid">
            {capabilityRows.map((row) => <article key={row.capability}>
              <span className="capability-status__icon">{row.badge}</span>
              <strong>{row.label}</strong>
              <b>{row.enabledCount} 个可用</b>
              <p>{row.model || "尚未配置可用模型"}</p>
              <small>{row.enabledCount > 0 ? "学生可正常创作" : "待配置"}</small>
            </article>)}
          </div>
        </AdminSection>
        <AdminSection title="快捷任务" description="从这里开始完成当前最常用的后台工作。">
          <div className="admin-action-center">
            {actions.map((item) => <a className={`admin-action-card admin-action-card--${item.tone}`} href={item.href} key={item.label}>
              <span>{item.count || "→"}</span>
              <div><strong>{item.label}</strong><small>{item.label === "添加作品" ? `${item.count} 件作品已加入` : "进入操作流程"}</small></div>
              <b>→</b>
            </a>)}
          </div>
        </AdminSection>
        <AdminSection title="最近加入的作品" description="管理员添加到平台的作品，后续可在作品管理中编辑和下架。" toolbar={<a href="/admin/showcase">查看全部 →</a>}>
          <div className="admin-list">
            {works.slice(0, 5).map((item) => <div key={item.assetId}>
              <span className="list-icon list-icon--blue">作</span>
              <p><strong>{item.title}</strong><small>{item.kind} · {item.ownerUserId}</small></p>
              <em>{item.reviewState === "approved" ? "已发布" : item.reviewState === "rejected" ? "已下架" : "待处理"}</em>
            </div>)}
            {works.length === 0 && <div><p><strong>还没有加入作品</strong><small>从“作品管理”添加第一件作品。</small></p></div>}
          </div>
        </AdminSection>
        <AdminSection title="后台范围" description="V1 只保留可上线验证的核心管理能力。">
          <div className="quick-actions">
            <a href="/admin/users">管理学生和老师账号</a>
            <a href="/admin/courses">上传和分发课件</a>
            <a href="/admin/showcase">维护作品内容</a>
            <a href="/admin/polish">配置基础提示词</a>
          </div>
        </AdminSection>
      </AdminPageLayout>
    </AdminShell>
  );
}
