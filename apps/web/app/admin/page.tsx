"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";

import { AdminPageLayout, AdminSection } from "./components/admin-page-layout";
import {
  CreativeWork,
  currentSession,
  ExpiringStaff,
  listCourseReviewQueue,
  listExpiringStaff,
  listMediaOperations,
  listProviders,
  listReviewWorks,
  listStaff,
  listStudents,
  ManagedStaff,
  ManagedStudent,
  ProviderSummary,
} from "../../src/api-client";

/** 首页运营总览展示的四类创作能力，顺序与 AI 能力中心一致。 */
const capabilityLabels: Record<string, string> = { text: "文字模型", image: "图片模型", video: "视频模型", music: "音乐模型" };
const capabilityBadges: Record<string, string> = { text: "文", image: "图", video: "影", music: "乐" };
const kindLabels: Record<string, string> = { webpage: "网页", html: "网页", image: "图片", video: "视频", music: "音乐" };

/** 工作台底部的常用入口：后台 10 个模块里最常点进来的四个。 */
const SHORTCUTS = [
  { href: "/admin/users?tab=batch", label: "批量开账号", hint: "按班级生成学生账号并下载凭据" },
  { href: "/admin/courses", label: "课件与课程", hint: "上传课件、建课、送审发布" },
  { href: "/admin/inspiration", label: "灵感卡", hint: "发布学生可直接开始的创作灵感" },
  { href: "/admin/agents", label: "智能体", hint: "用提示词定义写作文、算术等角色" },
];

export default function AdminHomePage() {
  const [works, setWorks] = useState<CreativeWork[]>([]);
  const [providers, setProviders] = useState<ProviderSummary[]>([]);
  const [students, setStudents] = useState<ManagedStudent[]>([]);
  const [staff, setStaff] = useState<ManagedStaff[]>([]);
  const [status, setStatus] = useState("");
  /** 需要处理的事：拿不到就显示 0，不阻断整页，避免一条接口挂掉工作台全空。 */
  const [pendingCourses, setPendingCourses] = useState(0);
  const [failedJobs, setFailedJobs] = useState(0);
  const [expiringStaff, setExpiringStaff] = useState<ExpiringStaff[]>([]);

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
    void listCourseReviewQueue(session.accessToken).then((courses) => setPendingCourses(courses.length)).catch(() => undefined);
    void listMediaOperations(session.accessToken, { state: "failed" }).then((jobs) => setFailedJobs(jobs.length)).catch(() => undefined);
    void listExpiringStaff(session.accessToken, session.organizationId).then(setExpiringStaff).catch(() => undefined);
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
  /** 待办四项：有数字才需要动作，全部为零时给一句「都处理完了」。 */
  const todoCount = pendingWorks + pendingCourses + failedJobs + expiringStaff.length;

  return (
    <>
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
          title="需要处理"
          description={todoCount === 0 ? "当前没有排队的事，新任务进来会出现在这里。" : `共 ${todoCount} 项等你处理；点右侧链接直接跳到对应模块。`}
        >
          <div className="admin-metrics">
            <article>
              <span>待审作品</span>
              <strong>{pendingWorks}</strong>
              <p>{pendingWorks > 0 ? <Link href="/admin/showcase?state=pending">去作品库处理 →</Link> : "没有待处理作品"}</p>
            </article>
            <article>
              <span>待审课程</span>
              <strong>{pendingCourses}</strong>
              <p>{pendingCourses > 0 ? <Link href="/admin/courses?tab=review">去审核 →</Link> : "没有待审课程"}</p>
            </article>
            <article>
              <span>生成失败任务</span>
              <strong>{failedJobs}</strong>
              <p>{failedJobs > 0 ? <Link href="/admin/providers?tab=jobs">去重试 →</Link> : "没有失败任务"}</p>
            </article>
            <article>
              <span>7 天内到期账号</span>
              <strong>{expiringStaff.length}</strong>
              <p>{expiringStaff.length > 0 ? <Link href="/admin/users">去续期 →</Link> : "近期无人到期"}</p>
            </article>
          </div>
          {expiringStaff.length > 0 && (
            <p className="admin-section__note">
              即将到期：{expiringStaff.slice(0, 5).map((item) => `${item.username}（${item.daysRemaining === 0 ? "今天" : `${item.daysRemaining} 天后`}）`).join("、")}
              {expiringStaff.length > 5 ? ` 等 ${expiringStaff.length} 人` : ""}。到期后无法登录，教师请先完成交接。
            </p>
          )}
        </AdminSection>

        <AdminSection
          title="AI 能力运行状态"
          description="文字、图片、视频和音乐四类能力是否已有可用模型；缺少供应商时学生端会提示老师先配置。"
          toolbar={missingCapabilities.length > 0
            ? <Link className="admin-primary-button" href="/admin/providers">去配置</Link>
            : <Link className="admin-button--quiet" href="/admin/providers">管理模型</Link>}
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
          title="常用入口"
          description="后台最常做的四件事；完整模块在左侧导航。"
        >
          <div className="admin-list">
            {SHORTCUTS.map((item) => (
              <div key={item.href}>
                <span className="list-icon list-icon--blue">→</span>
                <p><strong>{item.label}</strong><small>{item.hint}</small></p>
                <em><Link href={item.href}>打开</Link></em>
              </div>
            ))}
          </div>
        </AdminSection>

        <AdminSection
          title="最近加入的作品"
          description="管理员添加到平台的作品，可在作品库中编辑资料、发布和下架。"
          toolbar={<Link className="admin-button--quiet" href="/admin/showcase">查看全部</Link>}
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
    </>
  );
}
