"use client";

import { PropsWithChildren, useCallback, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";

import { clearSession, currentSession, getStudentAccess, isSessionExpiredError, StudentAccess } from "../../src/api-client";
import { expireSession } from "../../src/session-expiry";

// 这些页面必须永远能打开，不能被任何门禁拦住。否则旧令牌会让用户连
// 登录表单都看不到，形成"维护页 → 返回登录页 → 又是维护页"的死循环。
const PUBLIC_ROUTES = ["/login", "/admin/sign-in", "/setup"];

const PROTECTED_ROUTES = ["/workspace", "/projects", "/assets", "/agents", "/inspiration", "/showcase", "/works"];

function matches(pathname: string, route: string): boolean {
  return pathname === route || pathname.startsWith(`${route}/`);
}

function isPublicRoute(pathname: string): boolean {
  return PUBLIC_ROUTES.some((route) => matches(pathname, route));
}

function isProtectedRoute(pathname: string): boolean {
  return PROTECTED_ROUTES.some((route) => matches(pathname, route));
}

type GateState =
  | { kind: "checking" }
  | { kind: "ready" }
  | { kind: "maintenance"; access: StudentAccess }
  | { kind: "offline" };

export function StudentAccessGate({ children }: PropsWithChildren) {
  const pathname = usePathname();
  const router = useRouter();
  const [state, setState] = useState<GateState>({ kind: "checking" });
  const [retryToken, setRetryToken] = useState(0);

  const backToLogin = useCallback(() => {
    expireSession();
  }, []);

  useEffect(() => {
    if (isPublicRoute(pathname)) {
      setState({ kind: "ready" });
      return;
    }

    const session = currentSession();
    if (!session && isProtectedRoute(pathname)) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
      return;
    }
    if (!session || session.role !== "student") {
      setState({ kind: "ready" });
      return;
    }

    let cancelled = false;
    setState({ kind: "checking" });
    void getStudentAccess(session.accessToken)
      .then((access) => {
        if (cancelled) return;
        setState(access.enabled ? { kind: "ready" } : { kind: "maintenance", access });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        if (isSessionExpiredError(error)) {
          // 令牌失效（过期、被管理员强制下线、账号重建）：清掉本地会话回登录页，
          // 绝不能当成"大厅在维护"，那会把用户永久挡在门外。
          const redirect = isProtectedRoute(pathname);
          expireSession({ redirect });
          if (!redirect) setState({ kind: "ready" });
          return;
        }
        setState({ kind: "offline" });
      });

    return () => {
      cancelled = true;
    };
  }, [pathname, retryToken, router]);

  if (state.kind === "maintenance") {
    return (
      <main className="student-maintenance">
        <div className="student-maintenance__card">
          <span>🛠️</span>
          <p>CREATIVE HALL</p>
          <h1>{state.access.displayName}正在休息</h1>
          <strong>{state.access.maintenanceMessage || "创作大厅正在维护，请稍后再来。"}</strong>
          <div className="student-maintenance__actions">
            <a href="/login" onClick={clearSession}>返回登录页</a>
          </div>
        </div>
      </main>
    );
  }

  if (state.kind === "offline") {
    return (
      <main className="student-maintenance">
        <div className="student-maintenance__card">
          <span>📡</span>
          <p>CONNECTION</p>
          <h1>暂时连不上创作岛</h1>
          <strong>网络或服务刚刚抖了一下，点一下重试通常就好了。</strong>
          <div className="student-maintenance__actions">
            <button type="button" onClick={() => setRetryToken((token) => token + 1)}>重新连接</button>
            <button type="button" className="is-ghost" onClick={backToLogin}>重新登录</button>
          </div>
        </div>
      </main>
    );
  }

  return <>{children}</>;
}
