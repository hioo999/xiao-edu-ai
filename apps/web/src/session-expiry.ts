import { clearSession, currentSession, type PlatformRole } from "./api-client.ts";

// 令牌在服务端失效（过期 / 被强制下线 / 账号重建）时，后端统一回 401。
// 每个页面各自 catch 会让用户看到"无法读取课堂列表""加载失败"这类假故障，
// 所以这里在 fetch 层拦一次，清掉本地会话、把用户送回对应角色的登录页。

export const SESSION_EXPIRED_EVENT = "xingya:session-expired";

// 这些页面不跳转：登录页自己会提示，分享/演示页可能本来就允许匿名浏览。
const NO_REDIRECT_PREFIXES = ["/login", "/admin/sign-in", "/setup", "/share", "/play"];

function matchesPrefix(pathname: string, prefix: string): boolean {
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

export function loginPathForRole(role: PlatformRole | null | undefined): string {
  if (role === "platform_admin" || role === "organization_admin") return "/admin/sign-in";
  return "/login";
}

export function shouldRedirectOnExpiry(pathname: string): boolean {
  return !NO_REDIRECT_PREFIXES.some((prefix) => matchesPrefix(pathname, prefix));
}

function apiBase(): URL | null {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";
  try {
    return new URL(configured.endsWith("/") ? configured : `${configured}/`, window.location.origin);
  } catch {
    return null;
  }
}

function requestPath(input: RequestInfo | URL): string | null {
  try {
    const raw = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const url = new URL(raw, window.location.origin);
    if (url.protocol !== "https:" && url.protocol !== "http:") return null;
    const base = apiBase();
    if (!base) return null;
    // 线上是同源前缀（/api），本地是独立端口，两种都要认。
    const sameHost = url.origin === base.origin;
    const samePrefix = base.pathname === "/" ? url.origin === base.origin : matchesPrefix(url.pathname, base.pathname.replace(/\/$/, ""));
    if (!sameHost || !samePrefix) return null;
    return url.pathname;
  } catch {
    return null;
  }
}

let redirecting = false;

export function expireSession(options: { redirect?: boolean } = {}): void {
  if (redirecting) return;
  const redirect = options.redirect ?? true;
  const role = currentSession()?.role ?? null;
  const { pathname } = window.location;
  if (!redirect || !shouldRedirectOnExpiry(pathname)) {
    clearSession();
    return;
  }
  redirecting = true;
  clearSession();
  // 用整页跳转而不是 router.replace：清干净的会话需要一次彻底重挂载，
  // 否则残留的页面组件还会带着旧令牌继续发请求。
  window.location.assign(`${loginPathForRole(role)}?expired=1`);
}

let installed = false;

export function installSessionExpiryWatcher(): () => void {
  if (installed) return () => {};
  installed = true;

  const originalFetch = window.fetch.bind(window);
  const onExpired = () => expireSession();

  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const response = await originalFetch(input, init);
    if (response.status === 401) {
      const pathname = requestPath(input);
      // 登录接口自己的 401 是"密码错误"，交给表单提示，别把人踢走。
      if (pathname && !pathname.includes("/auth/")) {
        window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
      }
    }
    return response;
  };

  window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);

  return () => {
    window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
    window.fetch = originalFetch;
    installed = false;
  };
}
