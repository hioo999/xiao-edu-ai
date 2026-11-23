"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import {
  changePassword,
  clearSession,
  CurrentUser,
  currentSession,
  currentUser,
  destinationForRole,
  myCreditBalance,
  PlatformRole,
  signOut,
} from "../../src/api-client";
import { StudentTopBar } from "../components/student-topbar";
import styles from "./settings.module.css";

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
  const [session] = useState(() => currentSession());
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [credits, setCredits] = useState<number | null>(null);
  const [loading, setLoading] = useState(Boolean(session));
  const [loadError, setLoadError] = useState("");

  const [currentPassword, setCurrentPassword] = useState("");
  const [nextPassword, setNextPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedPassword, setSavedPassword] = useState(false);
  const [leaving, setLeaving] = useState(false);

  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    currentUser(session.accessToken)
      .then((next) => {
        if (cancelled) return;
        setUser(next);
        if (next.role === "student") {
          void myCreditBalance(session.accessToken)
            .then((wallet) => { if (!cancelled) setCredits(wallet.configured ? wallet.balance : null); })
            .catch(() => { if (!cancelled) setCredits(null); });
        }
      })
      .catch(() => { if (!cancelled) setLoadError("账号信息暂时读不到，请刷新页面或重新登录。"); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [session]);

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
    <main className={styles.shell}>
      {isStudent && <StudentTopBar active="/settings" />}

      <header className={styles.header}>
        {!isStudent && (
          <a className={styles.back} href={session ? destinationForRole(session.role) : "/login"}>← 返回工作台</a>
        )}
        <p className={styles.eyebrow}>ACCOUNT</p>
        <h1 className={styles.title}>账号设置</h1>
        <p className={styles.lead}>先确认这是你自己的账号，改密码，或者在共用设备上退出登录。</p>
      </header>

      {!session ? (
        <section className={styles.card}>
          <h2 className={styles.cardTitle}>还没有登录</h2>
          <p className={styles.cardLead}>登录后才能改密码、看自己的班级和积分。</p>
          <a className={styles.primaryButton} href="/login">去登录</a>
        </section>
      ) : (
        <>
          <section className={styles.identity} aria-live="polite">
            <span className={styles.avatar} aria-hidden="true">{(user?.username ?? user?.userId ?? "?").slice(0, 1).toUpperCase()}</span>
            <div className={styles.identityText}>
              <b className={styles.username}>{user?.username ?? (loading ? "正在读取账号…" : "账号信息不可用")}</b>
              <span className={styles.identityMeta}>
                {roleLabel}
                {isStudent && ` · ${user?.classId ? `班级 ${user.classId}` : "还没有分配班级"}`}
                {isStudent && credits !== null && ` · 剩 ${credits} 积分`}
              </span>
              {loadError && <span className={styles.identityError} role="alert">{loadError}</span>}
            </div>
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
    </main>
  );
}
