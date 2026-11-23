/**
 * UI 审查采样脚本（2026-11-22 审查用，保留以便复跑）
 *
 * 前置条件：
 *   1) 本地 API：PYTHONPATH=<repo> PLATFORM_DB_PATH=<db> uv run --project apps/api \
 *        python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000
 *   2) 前端：cd apps/web && corepack pnpm exec next dev --turbopack（普通 next dev 会撞 sandbox 删除保护）
 *   3) 库里要有三个可用会话：admin / teacher / student，令牌见下方 SESSIONS。
 *      会话行写入 access_sessions 时 expires_at 必须带时区（+00:00），否则后端比较报 500。
 *      建议在库的副本上操作，不要改 var/platform.db 原件。
 *   4) 在 apps/web 目录下运行（需要解析 @playwright/test）：node <此文件>
 *
 * 输出：/tmp/ui-review 下 88 张截图 + report.json（每页字号 / 点击区 / 溢出 / 报错明细）
 */
import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

import { metrics as metricsProbe } from "./layout-metrics.mjs";

const API = "http://127.0.0.1:8000";
const BASE = "http://127.0.0.1:3000";
const OUT = "/tmp/ui-review";
fs.mkdirSync(OUT, { recursive: true });

const SESSIONS = {
  admin: { userId: "admin-ohliang", organizationId: "org-001", role: "platform_admin", accessToken: "review-admin-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
  teacher: { userId: "teacher-review", organizationId: "org-001", role: "teacher", accessToken: "review-teacher-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
  student: { userId: "student-002", organizationId: "org-001", role: "student", accessToken: "review-student-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
};

const ROUTES = [
  ["/", "student", "home"],
  ["/login", "anon", "login"],
  ["/showcase", "student", "showcase"],
  ["/gallery", "student", "gallery"],
  ["/gallery/asset-c0fc846728f9", "student", "gallery-detail"],
  ["/works/asset-fb9c7daf9d3a", "student", "work-detail"],
  ["/workspace/chat", "student", "workspace-chat"],
  ["/workspace/html", "student", "workspace-html"],
  ["/workspace/image", "student", "workspace-image"],
  ["/workspace/music", "student", "workspace-music"],
  ["/workspace/video", "student", "workspace-video"],
  ["/agents", "student", "agents"],
  ["/inspiration", "student", "inspiration"],
  ["/projects", "student", "projects"],
  ["/courses", "student", "courses"],
  ["/assets", "student", "assets"],
  ["/student/reports", "student", "student-reports"],
  ["/play", "student", "play"],
  ["/teacher", "teacher", "teacher-home"],
  ["/teacher/classroom", "teacher", "teacher-classroom"],
  ["/teacher/classes", "teacher", "teacher-classes"],
  ["/teacher/courses", "teacher", "teacher-courses"],
  ["/teacher/flows", "teacher", "teacher-flows"],
  ["/teacher/review", "teacher", "teacher-review"],
  ["/teacher/reports", "teacher", "teacher-reports"],
  ["/teacher/exports", "teacher", "teacher-exports"],
  ["/admin", "admin", "admin-home"],
  ["/admin/organizations", "admin", "admin-orgs"],
  ["/admin/users", "admin", "admin-users"],
  ["/admin/providers", "admin", "admin-providers"],
  ["/admin/quotas", "admin", "admin-quotas"],
  ["/admin/moderation", "admin", "admin-moderation"],
  ["/admin/audit", "admin", "admin-audit"],
  ["/admin/operations", "admin", "admin-operations"],
  ["/admin/showcase", "admin", "admin-showcase"],
  ["/admin/courses", "admin", "admin-courses"],
  ["/admin/classrooms", "admin", "admin-classrooms"],
  ["/admin/assets", "admin", "admin-assets"],
  ["/admin/jobs", "admin", "admin-jobs"],
  ["/admin/agents", "admin", "admin-agents"],
  ["/admin/inspiration", "admin", "admin-inspiration"],
  ["/admin/settings", "admin", "admin-settings"],
  ["/admin/polish", "admin", "admin-polish"],
  ["/admin/sign-in", "anon", "admin-signin"],
  ["/setup", "anon", "setup"],
  ["/share/reviewshare01", "anon", "share"],
];

const VIEWPORTS = [
  { width: 1440, height: 900, tag: "desk" },
  { width: 390, height: 844, tag: "mob" },
];

// 分批跑：ROUTES="/a,/b" 只扫这几条，方便只复测某个盲区状态
const ONLY = (process.env.ROUTES || "").split(",").map((x) => x.trim()).filter(Boolean);
const routes = ONLY.length ? ROUTES.filter(([p]) => ONLY.includes(p)) : ROUTES;

const report = [];

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });

// 给跨源 API 补 CORS，等价线上 nginx 的 /api 反代
await context.route(`${API}/**`, async (route) => {
  try {
    const response = await route.fetch();
    const headers = { ...response.headers(), "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
    await route.fulfill({ response, headers });
  } catch {
    await route.abort();
  }
});
await context.route(`${API}/**`, async (route) => {
  if (route.request().method() === "OPTIONS") {
    return route.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" } });
  }
  return route.fallback();
});

for (const [routePath, role, slug] of routes) {
  const page = await context.newPage();
  const consoleErrors = [];
  const failedRequests = [];
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text().slice(0, 200)); });
  page.on("requestfailed", (r) => failedRequests.push(`${r.url().slice(0, 90)} ${r.failure()?.errorText ?? ""}`));
  await page.addInitScript((s) => {
    if (s) window.localStorage.setItem("ai-workbench-session", JSON.stringify(s));
    else window.localStorage.removeItem("ai-workbench-session");
  }, SESSIONS[role] ?? null);

  for (const vp of VIEWPORTS) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    let status = 0;
    try {
      const res = await page.goto(BASE + routePath, { waitUntil: "networkidle", timeout: 45000 });
      status = res?.status() ?? 0;
    } catch (e) {
      status = -1;
    }
    await page.waitForTimeout(700);
    await page.screenshot({ path: path.join(OUT, `${slug}-${vp.tag}.png`), fullPage: true });

    const metrics = await page.evaluate(metricsProbe);
    report.push({ routePath, role, slug, vp: vp.tag, status, consoleErrors: [...new Set(consoleErrors)].slice(0, 6), failed: [...new Set(failedRequests)].slice(0, 6), ...metrics });
  }
  await page.close();
}

fs.writeFileSync(path.join(OUT, "report.json"), JSON.stringify(report, null, 2));
console.log("done", report.length);
await browser.close();
