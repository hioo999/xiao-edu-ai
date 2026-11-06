"use client";

import { ReactNode, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Bot,
  Building2,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Gauge,
  GraduationCap,
  KeyRound,
  LayoutDashboard,
  Lightbulb,
  ListChecks,
  LoaderCircle,
  LockKeyhole,
  LogOut,
  Palette,
  ScrollText,
  School,
  Settings,
  ShieldCheck,
  UsersRound,
  type LucideIcon,
} from "lucide-react";

import { checkPlatformHealth, clearSession, currentSession, PlatformSession } from "../../../src/api-client";

type AdminNavItem = { href: string; label: string; icon: LucideIcon; description?: string };

const groups: Array<{ label: string; items: AdminNavItem[] }> = [
  { label: "平台概览", items: [{ href: "/admin", label: "工作台", icon: LayoutDashboard, description: "关键运营指标" }] },
  { label: "教学运营", items: [
    { href: "/admin/organizations", label: "账号分发", icon: Building2, description: "批量创建和分配账号" },
    { href: "/admin/users", label: "账号管理", icon: UsersRound, description: "师生生命周期" },
    { href: "/admin/courses", label: "课件管理", icon: GraduationCap, description: "上传和分发课件" },
    { href: "/admin/showcase", label: "作品管理", icon: Palette, description: "添加和维护作品" },
    { href: "/admin/assets", label: "添加作品", icon: Palette, description: "导入作品文件" },
    { href: "/admin/classrooms", label: "课堂管理", icon: School, description: "课堂开放与排课" },
  ] },
  { label: "AI 能力", items: [
    { href: "/admin/providers", label: "AI 能力中心", icon: Cpu, description: "模型供应商与降级" },
    { href: "/admin/agents", label: "智能体", icon: Bot, description: "学生可见 AI 伙伴" },
  ] },
  { label: "内容与安全", items: [
    { href: "/admin/inspiration", label: "灵感库", icon: Lightbulb, description: "发布创作灵感卡" },
    { href: "/admin/moderation", label: "安全审核", icon: ShieldCheck, description: "敏感词与审核模式" },
  ] },
  { label: "系统", items: [
    { href: "/admin/polish", label: "提示词配置", icon: Settings, description: "基础 AI 提示词" },
    { href: "/admin/quotas", label: "额度与调用", icon: Gauge, description: "额度与用量日志" },
    { href: "/admin/jobs", label: "生成任务", icon: ListChecks, description: "媒体任务队列" },
    { href: "/admin/audit", label: "安全审计", icon: ScrollText, description: "操作记录与导出" },
    { href: "/admin/operations", label: "系统运维", icon: Activity, description: "存储/队列/运行时" },
    { href: "/admin/settings", label: "系统设置", icon: Settings, description: "基础配置和操作记录" },
  ] },
];

export function AdminShell({ children, active = "/admin" }: { children: ReactNode; active?: string }) {
  const [collapsed, setCollapsed] = useState(false);
  const [session, setSession] = useState<PlatformSession | null>(null);
  const [isCheckingSession, setIsCheckingSession] = useState(true);
  const [isHealthy, setIsHealthy] = useState<boolean | null>(null);
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    const current = currentSession();
    if (!current || !["platform_admin", "organization_admin"].includes(current.role)) {
      router.replace(`/admin/sign-in?next=${encodeURIComponent(pathname)}`);
      return;
    }
    setSession(current);
    setIsCheckingSession(false);
    void checkPlatformHealth().then(setIsHealthy);
  }, [pathname, router]);

  function logout() {
    clearSession();
    router.replace("/admin/sign-in");
  }

  if (isCheckingSession || !session) {
    return <main className="admin-session-check"><span><LoaderCircle size={24} aria-hidden="true" /></span><p>正在验证管理员登录状态…</p></main>;
  }

  const roleLabel = session.role === "platform_admin" ? "平台管理员" : "机构管理员";
  const avatarLabel = session.role === "platform_admin" ? "管" : "机";
  const activeLabel = groups.flatMap((group) => group.items).find((item) => active === item.href)?.label ?? "工作台";
  return <div className={`admin-shell ${collapsed ? "admin-shell--collapsed" : ""}`}>
    <aside className="admin-sidebar" aria-label="后台主导航">
      <div className="admin-brand"><span><KeyRound size={21} aria-hidden="true" /></span>{!collapsed && <div><strong>星芽 AI</strong><small>运营控制台</small></div>}</div>
      <nav className="admin-nav">{groups.map((group) => <div className="admin-nav-group" key={group.label}>
        {!collapsed && <p>{group.label}</p>}
        {group.items.map((item) => {
          const Icon = item.icon;
          return <a className={active === item.href ? "is-active" : ""} href={item.href} key={item.href} title={item.label} aria-current={active === item.href ? "page" : undefined}><i><Icon size={18} strokeWidth={2} aria-hidden="true" /></i>{!collapsed && <span><b>{item.label}</b>{item.description && <small>{item.description}</small>}</span>}</a>;
        })}
      </div>)}</nav>
      <button className="admin-collapse" type="button" aria-label={collapsed ? "展开后台菜单" : "收起后台菜单"} onClick={() => setCollapsed((value) => !value)}>{collapsed ? <ChevronRight size={18} aria-hidden="true" /> : <><ChevronLeft size={17} aria-hidden="true" /> 收起菜单</>}</button>
    </aside>
    <section className="admin-main">
      <header className="admin-topbar"><div className="admin-topbar__title"><span className="admin-breadcrumb">星芽后台 / {activeLabel}</span><strong>星芽 AI 创作岛</strong></div><div className="admin-topbar__actions"><span className={`admin-live-dot ${isHealthy === false ? "is-degraded" : ""}`} role="status"><Activity size={14} aria-hidden="true" /> {isHealthy === null ? "正在检查系统" : isHealthy ? "系统运行正常" : "服务连接异常"}</span><span className="admin-user-label"><LockKeyhole size={14} aria-hidden="true" /> {roleLabel} · {session.userId}</span><span className="admin-avatar" title={roleLabel} aria-label={roleLabel}>{avatarLabel}</span><button className="admin-logout" type="button" onClick={logout}><LogOut size={14} aria-hidden="true" /> 退出</button></div></header>
      <div className="admin-content">{children}</div>
    </section>
  </div>;
}
