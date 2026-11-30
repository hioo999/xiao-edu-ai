"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import {
  AVATAR_KEYS,
  changePassword,
  clearSession,
  CurrentUser,
  currentSession,
  currentUser,
  destinationForRole,
  myCreditBalance,
  PlatformRole,
  PlatformSession,
  signOut,
  updateProfile,
} from "../../src/api-client";
import { StudentTopBar } from "../components/student-topbar";
import styles from "./settings.module.css";

/**
 * 内置头像：8 个图案，一律 24×24 视图框的线稿，颜色继承 currentColor。
 * 不做上传 —— 学生的真人照片要过内容审核，还得占存储，这一版刻意只给图案。
 */
const AVATAR_ART: Record<string, string> = {
  sprout: "M12 20v-6m0 0c0-3 2-5 5-5 0 3-2 5-5 5Zm0 0c0-3-2-5-5-5 0 3 2 5 5 5Z",
  star: "M12 4l2.3 4.9 5.2.6-3.9 3.6 1.1 5.1L12 15.9 7.3 18.2l1.1-5.1L4.5 9.5l5.2-.6L12 4Z",
  cloud: "M7.5 18h9a3.5 3.5 0 0 0 .4-7A5 5 0 0 0 7.3 10a4 4 0 0 0 .2 8Z",
  wave: "M4 14c2-3 4-3 6 0s4 3 6 0 3-3 4-1M4 19c2-3 4-3 6 0s4 3 6 0 3-3 4-1",
  flame: "M12 20c3 0 5-2 5-5 0-4-5-9-5-9s-1 3-3 5-2 3-2 4c0 3 2 5 5 5Z",
  leaf: "M5 19c0-8 5-13 14-13 0 9-5 14-14 13Zm0 0 9-9",
  moon: "M15 4a8 8 0 1 0 5 12 7 7 0 0 1-5-12Z",
  mountain: "M3 18h18L14 7l-3 5-2-2-6 8Z",
};

const AVATAR_LABELS: Record<string, string> = {
  sprout: "小芽",
  star: "星",
  cloud: "云",
  wave: "浪",
  flame: "火",
  leaf: "叶",
  moon: "月",
  mountain: "山",
};

function AvatarGlyph({ name }: { name: string }) {
  const path = AVATAR_ART[name];
  if (!path) return null;
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={path} />
    </svg>
  );
}

const roleLabels: Record<PlatformRole, string> = {
  platform_admin: "平台管理员",
  organization_admin: "机构管理员",
  teacher: "老师",
  student: "学生",
};

function loginPathFor(role: PlatformRole): string {
  return role === "platform_admin" || role === "organization_admin" ? "/admin/sign-in" : "/login";
}

type FieldErrors = { current?: string; next?: string; confirm?: string };

export default function AccountSettingsPage() {
  const router = useRouter();
  // 会话只能在水合后读：SSR 里读不到 localStorage，写成 useState(() => currentSession())
  // 会让首帧 HTML（未登录）和客户端首帧（已登录）不一致，React 直接报 #418 水合错误。
  // 所以先渲染「正在读取账号」，再由 effect 换成真实内容。
  const [session, setSession] = useState<PlatformSession | null>(null);
  const [sessionReady, setSessionReady] = useState(false);
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [credits, setCredits] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  const [currentPassword, setCurrentPassword] = useState("");
  const [nextPassword, setNextPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedPassword, setSavedPassword] = useState(false);
  const [leaving, setLeaving] = useState(false);

  // 资料表单：user 回来之后填充一次，之后以输入框为准，别把用户正在打的字冲掉。
  const [displayName, setDisplayName] = useState("");
  const [avatar, setAvatar] = useState("");
  const [profileReady, setProfileReady] = useState(false);
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileError, setProfileError] = useState("");
  const [profileSaved, setProfileSaved] = useState(false);

  useEffect(() => {
    const current = currentSession();
    setSession(current);
    setSessionReady(true);
    if (!current) { setLoading(false); return; }
    let cancelled = false;
    currentUser(current.accessToken)
      .then((next) => {
        if (cancelled) return;
        setUser(next);
        if (next.role === "student") {
          void myCreditBalance(current.accessToken)
            .then((wallet) => { if (!cancelled) setCredits(wallet.configured ? wallet.balance : null); })
            .catch(() => { if (!cancelled) setCredits(null); });
        }
      })
      .catch(() => { if (!cancelled) setLoadError("账号信息暂时读不到，请刷新页面或重新登录。"); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!user || profileReady) return;
    setDisplayName(user.displayName ?? "");
    setAvatar(user.avatar ?? "");
    setProfileReady(true);
  }, [user, profileReady]);

  function toLogin() {
    clearSession();
    router.replace(session ? loginPathFor(session.role) : "/login");
  }

  function validate(): FieldErrors {
    const errors: FieldErrors = {};
    if (!currentPassword) errors.current = "请输入当前密码。";
    if (nextPassword.length < 8) errors.next = "新密码至少 8 位。";
    else if (nextPassword === currentPassword) errors.next = "新密码不能和当前密码一样。";
    if (!confirmPassword) errors.confirm = "请再输一次新密码。";
    else if (confirmPassword !== nextPassword) errors.confirm = "两次输入的新密码不一样。";
    return errors;
  }

  async function submitPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!session) return;
    const errors = validate();
    setFieldErrors(errors);
    setFormError("");
    if (Object.keys(errors).length) return;
    setSaving(true);
    try {
      await changePassword(session.accessToken, currentPassword, nextPassword);
      // 服务端会吊销这个账号的全部会话，这里只能清掉本地态并回登录页。
      setSavedPassword(true);
      window.setTimeout(toLogin, 1600);
    } catch (error) {
      setFormError(error instanceof Error ? error.message : "修改密码失败，请稍后再试。");
      setSaving(false);
    }
  }

  async function submitProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!session) return;
    setProfileError("");
    setProfileSaved(false);
    setProfileSaving(true);
    try {
      const saved = await updateProfile(session.accessToken, displayName.trim(), avatar);
      setDisplayName(saved.displayName);
      setAvatar(saved.avatar);
      // 本地 /auth/me 的缓存副本也要跟着改，否则返回别的页面还是旧昵称。
      setUser((current) => (current ? { ...current, displayName: saved.displayName, avatar: saved.avatar } : current));
      setProfileSaved(true);
    } catch (error) {
      setProfileError(error instanceof Error ? error.message : "保存资料失败，请稍后再试。");
    } finally {
      setProfileSaving(false);
    }
  }

  async function logout() {
    setLeaving(true);
    await signOut(session?.accessToken).catch(() => undefined);
    toLogin();
  }

  // 外壳按会话里的角色先定下来：等 /auth/me 回来再定会先闪一下老师版顶栏。
  const activeRole = user?.role ?? session?.role ?? null;
  const isStudent = activeRole === "student";
  const roleLabel = activeRole ? roleLabels[activeRole] : "未登录";

  return (
    <>
      {/* 顶栏必须在内容栏外面：它自己有 1120 的宽度规则，塞进 720 的内容里会被挤成三行。
          但它自身没有左右内边距（首页靠外层容器给），所以这里补一层带 24px 轨道的壳。 */}
      {isStudent && (
        <div className={styles.topbarRail}>
          <StudentTopBar active="/settings" />
        </div>
      )}

      <main className={styles.shell}>
        <div className={styles.rail}>
          <header className={styles.header}>
            {!isStudent && (
              <a className={styles.back} href={session ? destinationForRole(session.role) : "/login"}>← 返回工作台</a>
            )}
            <p className={styles.eyebrow}>ACCOUNT</p>
            <h1 className={styles.title}>账号设置</h1>
            <p className={styles.lead}>先确认这是你自己的账号，改昵称和头像、改密码，或者在共用设备上退出登录。</p>
          </header>

          {!sessionReady ? (
            <section className={styles.card} aria-busy="true">
              <h2 className={styles.cardTitle}>正在读取账号</h2>
              <p className={styles.cardLead}>正在确认这台设备上登的是谁…</p>
            </section>
          ) : !session ? (
            <section className={styles.card}>
              <h2 className={styles.cardTitle}>还没有登录</h2>
              <p className={styles.cardLead}>登录后才能改密码、看自己的班级和积分。</p>
              <a className={styles.primaryButton} href="/login">去登录</a>
            </section>
          ) : (
        <>
          <section className={styles.identity} aria-live="polite">
            <span className={styles.avatar} aria-hidden="true">
              {avatar ? <AvatarGlyph name={avatar} /> : (displayName || user?.username || user?.userId || "?").slice(0, 1).toUpperCase()}
            </span>
            <div className={styles.identityText}>
              <b className={styles.username}>{displayName || user?.username || (loading ? "正在读取账号…" : "账号信息不可用")}</b>
              <span className={styles.identityMeta}>
                {displayName && user?.username ? `@${user.username} · ` : ""}
                {roleLabel}
                {isStudent && ` · ${user?.classId ? `班级 ${user.classId}` : "还没有分配班级"}`}
                {isStudent && credits !== null && ` · 剩 ${credits} 积分`}
              </span>
              {loadError && <span className={styles.identityError} role="alert">{loadError}</span>}
            </div>
          </section>

          <section className={styles.card}>
            <h2 className={styles.cardTitle}>个人资料</h2>
            <p className={styles.cardLead}>昵称和头像只有自己人看得见，登录名不会跟着变。头像从下面 8 个图案里挑一个。</p>
            <form className={styles.form} onSubmit={(event) => void submitProfile(event)} noValidate>
              <label className={styles.field} htmlFor="display-name">
                <span>昵称</span>
                <input
                  id="display-name"
                  type="text"
                  maxLength={24}
                  placeholder={user?.username ?? "给自己起个名字"}
                  value={displayName}
                  onChange={(event) => { setDisplayName(event.target.value); setProfileSaved(false); }}
                  disabled={profileSaving}
                />
                <small className={styles.fieldHint}>最多 24 个字。留空就显示登录名。</small>
              </label>
              <fieldset className={styles.avatarPicker}>
                <legend>头像</legend>
                <div className={styles.avatarGrid}>
                  {AVATAR_KEYS.map((key) => (
                    <button
                      key={key}
                      type="button"
                      className={avatar === key ? `${styles.avatarOption} ${styles.avatarOptionActive}` : styles.avatarOption}
                      aria-pressed={avatar === key}
                      aria-label={`头像：${AVATAR_LABELS[key]}${avatar === key ? "（已选，再点一次取消）" : ""}`}
                      title={AVATAR_LABELS[key]}
                      onClick={() => { setAvatar(avatar === key ? "" : key); setProfileSaved(false); }}
                      disabled={profileSaving}
                    >
                      <AvatarGlyph name={key} />
                    </button>
                  ))}
                </div>
              </fieldset>
              {profileError && <p className={styles.formError} role="alert">{profileError}</p>}
              {profileSaved && <p className={styles.formSuccess} role="status">资料已保存。</p>}
              <button className={styles.primaryButton} type="submit" disabled={profileSaving}>
                {profileSaving ? "保存中…" : "保存资料"}
              </button>
            </form>
          </section>

          <section className={styles.card}>
            <h2 className={styles.cardTitle}>改密码</h2>
            <p className={styles.cardLead}>新密码至少 8 位。改完之后这次登录会失效，需要用新密码重新登录一次。</p>
            <form className={styles.form} onSubmit={(event) => void submitPassword(event)} noValidate>
              <label className={styles.field} htmlFor="current-password">
                <span>当前密码</span>
                <input
                  id="current-password"
                  type="password"
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(event) => setCurrentPassword(event.target.value)}
                  aria-invalid={Boolean(fieldErrors.current)}
                  aria-describedby={fieldErrors.current ? "current-password-error" : undefined}
                  disabled={saving || savedPassword}
                />
                {fieldErrors.current && <small className={styles.fieldError} id="current-password-error" role="alert">{fieldErrors.current}</small>}
              </label>
              <label className={styles.field} htmlFor="next-password">
                <span>新密码</span>
                <input
                  id="next-password"
                  type="password"
                  autoComplete="new-password"
                  value={nextPassword}
                  onChange={(event) => setNextPassword(event.target.value)}
                  aria-invalid={Boolean(fieldErrors.next)}
                  aria-describedby={fieldErrors.next ? "next-password-error" : undefined}
                  disabled={saving || savedPassword}
                />
                {fieldErrors.next && <small className={styles.fieldError} id="next-password-error" role="alert">{fieldErrors.next}</small>}
              </label>
              <label className={styles.field} htmlFor="confirm-password">
                <span>再输一次新密码</span>
                <input
                  id="confirm-password"
                  type="password"
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  aria-invalid={Boolean(fieldErrors.confirm)}
                  aria-describedby={fieldErrors.confirm ? "confirm-password-error" : undefined}
                  disabled={saving || savedPassword}
                />
                {fieldErrors.confirm && <small className={styles.fieldError} id="confirm-password-error" role="alert">{fieldErrors.confirm}</small>}
              </label>
              {formError && <p className={styles.formError} role="alert">{formError}</p>}
              {savedPassword && <p className={styles.formSuccess} role="status">密码已改好。正在回到登录页，请用新密码登录。</p>}
              {/* 隐藏的用户名交给密码管理器：没有它 Chrome 会提示「密码表单缺少用户名字段」，
                  自动填充也容易把三个密码框认成一串。 */}
              <input className={styles.visuallyHidden} type="text" name="username" autoComplete="username" value={user?.username ?? ""} readOnly tabIndex={-1} aria-hidden="true" />
              <button className={styles.primaryButton} type="submit" disabled={saving || savedPassword}>
                {saving ? "保存中…" : savedPassword ? "已保存" : "保存新密码"}
              </button>
            </form>
          </section>

          <section className={styles.card}>
            <h2 className={styles.cardTitle}>退出登录</h2>
            <p className={styles.cardLead}>教室共用的电脑或平板上，用完请退出，下一个人才能登进自己的账号。</p>
            <button className={styles.dangerButton} type="button" onClick={() => void logout()} disabled={leaving}>
              {leaving ? "正在退出…" : "退出登录"}
            </button>
          </section>
          </>
          )}
        </div>
      </main>
    </>
  );
}
