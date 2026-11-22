/**
 * DOM class 采集：44 路由真实渲染后，收集页面上实际出现的全部 class 名。
 * 与 globals.css 引用的 class 求差集，即为「从未渲染过」的死样式候选。
 *
 * 用法：cp 到 apps/web 下执行 node <file>
 */
import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const API = "http://127.0.0.1:8000";
const WEB = "http://127.0.0.1:3000";
const TOOLS = path.resolve(process.cwd(), "../../docs/reviews/2026-11-22-ui-audit/tools");

const SESSIONS = {
  admin: { userId: "admin-ohliang", role: "platform_admin", token: "review-admin-token-0001" },
  teacher: { userId: "teacher-review", role: "teacher", token: "review-teacher-token-0001" },
  student: { userId: "student-002", role: "student", token: "review-student-token-0001" },
};

const probe = () => {
  const set = new Set();
  for (const el of document.querySelectorAll("*")) {
    for (const c of el.classList) set.add(c);
  }
  return [...set];
};

const prev = JSON.parse(fs.readFileSync(path.join(TOOLS, "audit-report.json"), "utf8"));
const routes = [];
for (const r of prev) {
  if (r.vp !== "desk") continue;
  if (!routes.find((x) => x.path === r.routePath)) routes.push({ path: r.routePath, role: r.role });
}

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
await ctx.route(`${API}/**`, async (route) => {
  if (route.request().method() === "OPTIONS") {
    return route.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" } });
  }
  try {
    const res = await route.fetch();
    await route.fulfill({ response: res, headers: { ...res.headers(), "access-control-allow-origin": "*" } });
  } catch { await route.abort(); }
});

const all = new Set();
const perRoute = {};
for (const r of routes) {
  const page = await ctx.newPage();
  const s = SESSIONS[r.role];
  if (s) {
    await page.addInitScript((v) => {
      localStorage.setItem("ai-workbench-session", JSON.stringify({ userId: v.userId, organizationId: "org-001", role: v.role, accessToken: v.token, expiresAt: "2099-01-01T00:00:00.000Z" }));
    }, s);
  }
  try {
    await page.goto(WEB + r.path, { waitUntil: "networkidle", timeout: 45000 });
    await page.waitForTimeout(500);
    // 滚动触发懒加载区块
    await page.evaluate(async () => {
      const step = window.innerHeight * 0.9;
      for (let y = 0; y < document.body.scrollHeight; y += step) {
        window.scrollTo(0, y);
        await new Promise((res) => setTimeout(res, 45));
      }
      window.scrollTo(0, 0);
    });
    await page.waitForTimeout(200);
    const found = await page.evaluate(probe);
    perRoute[r.path] = found.length;
    for (const c of found) all.add(c);
    console.log(`${String(found.length).padStart(4)}  ${r.path}`);
  } catch (e) {
    console.log(`ERR ${r.path} :: ${String(e).slice(0, 60)}`);
    perRoute[r.path] = -1;
  }
  await page.close();
}

await browser.close();
fs.writeFileSync(path.join(TOOLS, "dom-classes.json"), JSON.stringify({ total: all.size, perRoute, classes: [...all].sort() }, null, 1));
console.log(`\n累计出现 ${all.size} 个 class，来自 ${Object.keys(perRoute).length} 路由`);
