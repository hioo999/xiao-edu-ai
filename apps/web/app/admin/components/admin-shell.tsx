"use client";

import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  Bot,
  ChevronLeft,
  ChevronRight,
  Cpu,
  GraduationCap,
  LayoutDashboard,
  Lightbulb,
  LoaderCircle,
  LogOut,
  Menu,
  Moon,
  Palette,
  School,
  Settings,
  ShieldCheck,
  Sun,
  UsersRound,
  type LucideIcon,
} from "lucide-react";

import {
  changePassword,
  checkPlatformHealth,
  clearSession,
  currentSession,
  listCourseReviewQueue,
  listReviewWorks,
  PlatformSession,
  signOut,
} from "../../../src/api-client";
import { Drawer } from "./admin-ui-kit";
import { useAdminTheme } from "./admin-theme";

/** 模块内的分区，对应页面原来的横向 tab（`?tab=`）。 */
type AdminNavChild = { tab: string; label: string };

type AdminNavItem = { href: string; label: string; icon: LucideIcon; children?: AdminNavChild[] };

type AdminBadges = { works: number; courses: number };

/**
 * 导航项对应的待办数。
 *
 * 待审课程与待处理作品都藏在页面内部，管理员不点进去就不知道有活等着；
 * 攒够一批才想起来处理，学生那边就一直看不到新作品。
 */
function navBadgeCount(badges: AdminBadges, href: string): number {
  if (href === "/admin/showcase") return badges.works;
  if (href === "/admin/courses") return badges.courses;
  return 0;
}

/**
 * 后台导航：5 组 10 项，当前项展开它的分区。
 * 合并规则见 docs/admin-refactor.md —— 作品与添加作品合一、额度/任务/运维并入 AI 能力中心、
 * 审核与审计合并为内容安全、提示词配置并入系统设置。
 *
 * `children` 的 tab 值与页面里 `useTabFromQuery` 的白名单一一对应：
 * 侧栏点的是 `?tab=xxx`，页面照旧只认 query，两边不需要额外同步。
 */
export const adminNavGroups: Array<{ label: string; items: AdminNavItem[] }> = [
  { label: "概览", items: [{ href: "/admin", label: "工作台", icon: LayoutDashboard }] },
  {
    label: "用户与班级",
    items: [
      {
        href: "/admin/users",
        label: "账号管理",
        icon: UsersRound,
        children: [
          { tab: "directory", label: "账号目录" },
          { tab: "batch", label: "批量创建" },
        ],
      },
      { href: "/admin/classrooms", label: "课堂与排课", icon: School },
    ],
  },
  {
    label: "内容",
    items: [
      {
        href: "/admin/showcase",
        label: "作品库",
        icon: Palette,
        children: [
          { tab: "library", label: "作品列表" },
          { tab: "import", label: "批量导入" },
          { tab: "trash", label: "回收站" },
        ],
      },
      {
        href: "/admin/courses",
        label: "课件与课程",
        icon: GraduationCap,
        children: [
          { tab: "materials", label: "课件管理" },
          { tab: "courses", label: "课程管理" },
          { tab: "review", label: "待审课程" },
        ],
      },
      {
        href: "/admin/inspiration",
        label: "灵感卡",
        icon: Lightbulb,
        children: [
          { tab: "list", label: "灵感卡列表" },
          { tab: "create", label: "发布灵感卡" },
        ],
      },
    ],
  },
  {
    label: "AI",
    items: [
      {
        href: "/admin/providers",
        label: "AI 能力中心",
        icon: Cpu,
        children: [
          { tab: "suppliers", label: "供应商与模型" },
          { tab: "quota", label: "额度与积分" },
          { tab: "jobs", label: "生成任务" },
          { tab: "runtime", label: "系统运行时" },
        ],
      },
      { href: "/admin/agents", label: "智能体", icon: Bot },
    ],
  },
  {
    label: "治理与系统",
    items: [
      {
        href: "/admin/moderation",
        label: "内容安全",
        icon: ShieldCheck,
        children: [
          { tab: "policy", label: "审核策略" },
          { tab: "audit", label: "审计日志" },
        ],
      },
      {
        href: "/admin/settings",
        label: "系统",
        icon: Settings,
        children: [
          { tab: "basic", label: "基础设置" },
          { tab: "prompts", label: "提示词配置" },
        ],
      },
    ],
  },
];

/** 旧路径归到合并后的导航项，避免合并后侧栏没有高亮。 */
const legacyAliases: Record<string, string> = {
  "/admin/assets": "/admin/showcase",
  "/admin/quotas": "/admin/providers",
  "/admin/jobs": "/admin/providers",
  "/admin/operations": "/admin/providers",
  "/admin/audit": "/admin/moderation",
  "/admin/polish": "/admin/settings",
  "/admin/organizations": "/admin/users",
};

function resolveActiveHref(pathname: string): string {
  const all = adminNavGroups.flatMap((group) => group.items);
  if (legacyAliases[pathname]) return legacyAliases[pathname];
  let matched = "";
  for (const item of all) {
    if (item.href === "/admin") continue;
    if (pathname === item.href || pathname.startsWith(`${item.href}/`)) {
      if (item.href.length > matched.length) matched = item.href;
    }
  }
  if (matched) return matched;
  if (legacyAliases[Object.keys(legacyAliases).find((from) => pathname.startsWith(`${from}/`)) ?? ""]) {
    const from = Object.keys(legacyAliases).find((item) => pathname.startsWith(`${item}/`));
    if (from) return legacyAliases[from];
  }
  return "/admin";
}

/**
 * active 参数保留只为兼容旧调用点，实际高亮由 pathname 推导 ——
 * 之前所有页面都没传 active，默认值恒为 "/admin"，导致任何页面都高亮「工作台」。
 */
export function AdminShell({ children, active }: { children: ReactNode; active?: string }) {
  void active;
  const { theme, toggle } = useAdminTheme();
  const [collapsed, setCollapsed] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const [session, setSession] = useState<PlatformSession | null>(null);
  const [isCheckingSession, setIsCheckingSession] = useState(true);
  const [isHealthy, setIsHealthy] = useState<boolean | null>(null);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [nextPassword, setNextPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordError, setPasswordError] = useState("");
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordDone, setPasswordDone] = useState(false);
  const [badges, setBadges] = useState<AdminBadges>({ works: 0, courses: 0 });
  const pathname = usePathname();
  const router = useRouter();
  const searchParams = useSearchParams();
  const tabParam = searchParams?.get("tab") ?? null;

  useEffect(() => {
    const current = currentSession();
    if (!current || !["platform_admin", "organization_admin"].includes(current.role)) {
      router.replace(`/admin/sign-in?next=${encodeURIComponent(pathname)}`);
      return;
    }
    setSession(current);
    setIsCheckingSession(false);
  }, [pathname, router]);

  // 健康检查不必随路由重复请求，外壳现在常驻，进后台跑一次即可。
  useEffect(() => {
    void checkPlatformHealth().then(setIsHealthy);
  }, []);

  /**
   * 侧栏待办角标。
   *
   * 两个队列接口本来就全量返回，直接取长度，不再加计数端点 —— 为了两个数字
   * 多开一条后端路由并不划算。切页时刷一次，另加 60 秒轮询兜底：
   * 审核完停在原页不动，角标也会自己减下来。
   */
  useEffect(() => {
    if (!session) return;
    const token = session.accessToken;
    let cancelled = false;
    const sync = async () => {
      const [works, courses] = await Promise.all([
        listReviewWorks(token).then((items) => items.filter((work) => work.reviewState === "pending").length).catch(() => 0),
        // 机构管理员之外的角色没有课程审核权限，403 就当作 0，不弹错。
        listCourseReviewQueue(token).then((items) => items.length).catch(() => 0),
      ]);
      if (!cancelled) setBadges({ works, courses });
    };
    void sync();
    const timer = window.setInterval(() => void sync(), 60_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [pathname, session]);

  useEffect(() => {
    setNavOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!navOpen) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setNavOpen(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [navOpen]);

  const logout = useCallback(() => {
    // 先吊销服务端会话再清本地：只清本地的话，令牌在到期前仍然能用。
    void signOut(currentSession()?.accessToken).finally(() => router.replace("/admin/sign-in"));
  }, [router]);

  const closePasswordDrawer = useCallback(() => {
    if (passwordBusy) return;
    setPasswordOpen(false);
    setCurrentPassword("");
    setNextPassword("");
    setConfirmPassword("");
    setPasswordError("");
    setPasswordDone(false);
  }, [passwordBusy]);

  const submitPassword = useCallback(async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!session) return;
    if (nextPassword.length < 8) {
      setPasswordError("新密码至少 8 位。");
      return;
    }
    if (nextPassword !== confirmPassword) {
      setPasswordError("两次输入的新密码不一致。");
      return;
    }
    setPasswordBusy(true);
    setPasswordError("");
    try {
      await changePassword(session.accessToken, currentPassword, nextPassword);
      // 服务端已吊销全部会话，这里只能清本地态并回登录页
      setPasswordDone(true);
      window.setTimeout(() => {
        clearSession();
        router.replace("/admin/sign-in");
      }, 1400);
    } catch (error) {
      setPasswordError(error instanceof Error ? error.message : "修改密码失败，请稍后再试。");
      setPasswordBusy(false);
    }
  }, [confirmPassword, currentPassword, nextPassword, router, session]);

  if (isCheckingSession || !session) {
    return (
      <main className="admin-session-check">
        <span><LoaderCircle size={22} aria-hidden="true" /></span>
        <p>正在验证管理员登录状态…</p>
      </main>
    );
  }

  const activeHref = resolveActiveHref(pathname);
  const roleLabel = session.role === "platform_admin" ? "平台管理员" : "机构管理员";
  const avatarLabel = session.role === "platform_admin" ? "管" : "机";
  const activeItem = adminNavGroups.flatMap((group) => group.items).find((item) => item.href === activeHref);
  const activeLabel = activeItem?.label ?? "工作台";
  /**
   * 当前分区：URL 里的 ?tab= 优先，缺省时算第一个 —— 与页面 `useTabFromQuery` 的兜底值一致，
   * 否则点进模块时侧栏会一个子项都不高亮。
   */
  const activeTab = activeItem?.children
    ? (activeItem.children.some((child) => child.tab === tabParam) ? tabParam! : activeItem.children[0].tab)
    : null;
  const activeChildLabel = activeItem?.children?.find((child) => child.tab === activeTab)?.label ?? "";
  const healthLabel = isHealthy === null ? "正在检查服务状态" : isHealthy ? "服务运行正常" : "服务连接异常";

  return (
    <div
      className={["admin-shell", collapsed ? "admin-shell--collapsed" : "", navOpen ? "admin-shell--nav-open" : ""].filter(Boolean).join(" ")}
    >
      <aside className="admin-sidebar" aria-label="后台主导航">
        <div className="admin-brand">
          <span aria-hidden="true"><LayoutDashboard size={18} /></span>
          {!collapsed && (
            <div>
              <strong>星芽 AI</strong>
              <small>运营控制台</small>
            </div>
          )}
        </div>
        <nav className="admin-nav">
          {adminNavGroups.map((group) => (
            <div className="admin-nav-group" key={group.label}>
              {!collapsed && <p>{group.label}</p>}
              {group.items.map((item) => {
                const Icon = item.icon;
                const isActive = activeHref === item.href;
                const badge = navBadgeCount(badges, item.href);
                return (
                  <div className="admin-nav-item" key={item.href}>
                    <Link
                      className={isActive ? "is-active" : ""}
                      href={item.href}
                      title={badge > 0 ? `${item.label}（${badge} 项待办）` : item.label}
                      aria-current={isActive && !activeTab ? "page" : undefined}
                    >
                      <i><Icon size={16} strokeWidth={1.9} aria-hidden="true" /></i>
                      {!collapsed && (
                        <span>
                          <b>{item.label}</b>
                          {badge > 0 && <em className="admin-nav-badge" aria-label={`${badge} 项待办`}>{badge > 99 ? "99+" : badge}</em>}
                        </span>
                      )}
                      {/* 收起态只剩图标，用一个小圆点提示「这里有待办」，点开侧栏才看数字。 */}
                      {collapsed && badge > 0 && <em className="admin-nav-dot" aria-hidden="true" />}
                    </Link>
                    {/* 模块内的分区直接铺在侧栏里：省掉页面顶部那条 tab，少一次点击也少一层遮挡。 */}
                    {isActive && item.children && !collapsed && (
                      <div className="admin-subnav">
                        {item.children.map((child) => {
                          const childActive = activeTab === child.tab;
                          return (
                            <Link
                              key={child.tab}
                              href={`${item.href}?tab=${child.tab}`}
                              className={childActive ? "is-active" : ""}
                              aria-current={childActive ? "page" : undefined}
                            >
                              {child.label}
                            </Link>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          ))}
        </nav>
        <button
          className="admin-collapse"
          type="button"
          aria-label={collapsed ? "展开后台菜单" : "收起后台菜单"}
          onClick={() => setCollapsed((value) => !value)}
        >
          {collapsed ? <ChevronRight size={16} aria-hidden="true" /> : <><ChevronLeft size={15} aria-hidden="true" /> 收起</>}
        </button>
      </aside>

      <div className="admin-scrim" role="presentation" onClick={() => setNavOpen(false)} />

      <section className="admin-main">
        <header className="admin-topbar">
          <div className="admin-topbar__title">
            <button
              className="admin-nav-toggle"
              type="button"
              aria-label={navOpen ? "关闭菜单" : "打开菜单"}
              aria-expanded={navOpen}
              onClick={() => setNavOpen((value) => !value)}
            >
              <Menu size={17} aria-hidden="true" />
            </button>
            <span className="admin-breadcrumb">
              <b>{activeLabel}</b>
              {activeChildLabel && <><i aria-hidden="true">›</i><em>{activeChildLabel}</em></>}
            </span>
          </div>
          <div className="admin-topbar__actions">
            <button
              className="admin-theme-toggle"
              type="button"
              onClick={toggle}
              aria-label={theme === "light" ? "切换到暗色模式" : "切换到明亮模式"}
              title={theme === "light" ? "切换到暗色模式" : "切换到明亮模式"}
            >
              {theme === "light" ? <Moon size={14} aria-hidden="true" /> : <Sun size={14} aria-hidden="true" />}
              <span>{theme === "light" ? "暗色" : "明亮"}</span>
            </button>
            <span className={`admin-live-dot ${isHealthy === false ? "is-degraded" : ""}`} role="status" title={healthLabel} aria-label={healthLabel} />
            <button
              className="admin-user-label admin-password-trigger"
              type="button"
              onClick={() => setPasswordOpen(true)}
              title="修改登录密码"
            >
              <span className="admin-user-label__text">{roleLabel} · {session.userId}</span>
              <span className="admin-password-trigger__short">改密</span>
            </button>
            <span className="admin-avatar" title={roleLabel} aria-label={roleLabel}>{avatarLabel}</span>
            <button className="admin-logout" type="button" onClick={logout}>
              <LogOut size={12} aria-hidden="true" /> 退出
            </button>
          </div>
        </header>
        <div className="admin-content">{children}</div>
      </section>

      <Drawer
        open={passwordOpen}
        title="修改登录密码"
        description="保存后该账号的全部登录会话会立即失效，需要用新密码重新登录。"
        onClose={closePasswordDrawer}
        width={440}
        footer={
          <>
            <button className="admin-secondary-button" type="button" onClick={closePasswordDrawer} disabled={passwordBusy || passwordDone}>
              取消
            </button>
            <button className="admin-primary-button" type="submit" form="admin-password-form" disabled={passwordBusy || passwordDone}>
              {passwordBusy ? "保存中…" : "保存新密码"}
            </button>
          </>
        }
      >
        <form className="admin-password-form" id="admin-password-form" onSubmit={submitPassword}>
          <label>
            当前密码
            <input
              autoComplete="current-password"
              onChange={(event) => setCurrentPassword(event.target.value)}
              required
              type="password"
              value={currentPassword}
            />
          </label>
          <label>
            新密码
            <input
              autoComplete="new-password"
              minLength={8}
              onChange={(event) => setNextPassword(event.target.value)}
              required
              type="password"
              value={nextPassword}
            />
          </label>
          <label>
            确认新密码
            <input
              autoComplete="new-password"
              minLength={8}
              onChange={(event) => setConfirmPassword(event.target.value)}
              required
              type="password"
              value={confirmPassword}
            />
          </label>
          {passwordError && <p className="admin-feedback admin-feedback--danger" role="alert">{passwordError}</p>}
          {passwordDone && <p className="admin-feedback admin-feedback--success">密码已更新，正在退出到登录页…</p>}
          <p className="admin-field__hint">新密码至少 8 位，建议同时包含字母和数字。</p>
        </form>
      </Drawer>
    </div>
  );
}
