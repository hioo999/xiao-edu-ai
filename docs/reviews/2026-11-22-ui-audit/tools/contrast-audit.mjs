/**
 * 对比度扫描：找出真实渲染下「文字与背景对比度不足」的元素。
 *
 * 用法（需先起本地 API:8000 与 next dev:3000）：
 *   cp docs/reviews/2026-11-22-ui-audit/tools/contrast-audit.mjs apps/web/.contrast.mjs
 *   cd apps/web && node .contrast.mjs && rm .contrast.mjs
 *   （脚本依赖 apps/web 下的 @playwright/test，故须复制到 apps/web 运行）
 *
 * 原理：对每个可见文本元素，向上遍历父链收集背景色（半透明层逐层混合），
 * 按 WCAG 相对亮度算对比度。渐变背景（background-image）无法反推实际落点色，
 * 会标记 risky:true，仅供参考；纯色卡片上的问题为确定结论。
 */
import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

import { probe } from "./contrast-probe.mjs";

const API = "http://127.0.0.1:8000";
const WEB = "http://127.0.0.1:3000";
const TOOLS = path.resolve(process.cwd(), "../../docs/reviews/2026-11-22-ui-audit/tools");
const OUT = path.join(TOOLS, "contrast-report.json");

const SESSIONS = {
  admin: { userId: "admin-ohliang", role: "platform_admin", token: "review-admin-token-0001" },
  teacher: { userId: "teacher-review", role: "teacher", token: "review-teacher-token-0001" },
  student: { userId: "student-002", role: "student", token: "review-student-token-0001" },
};

const prev = JSON.parse(fs.readFileSync(path.join(TOOLS, "audit-report.json"), "utf8"));
const only = (process.env.ROUTES || "").split(",").map((x) => x.trim()).filter(Boolean);
const routes = [];
for (const r of prev) {
  if (r.vp !== "desk") continue;
  if (!routes.find((x) => x.path === r.routePath)) routes.push({ path: r.routePath, role: r.role, slug: r.slug });
}
// 分批跑：ROUTES="/a,/b" 只扫这几条，避免整轮 40 分钟里一条超时把整批拖死
if (only.length) {
  const kept = routes.filter((x) => only.includes(x.path));
  routes.length = 0;
  routes.push(...kept);
  console.log(`仅扫描 ${routes.length} 条：${routes.map((x) => x.path).join(" ")}`);
}


const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
await ctx.route(`${API}/**`, async (route) => {
  if (route.request().method() === "OPTIONS") {
    return route.fulfill({
      status: 204,
      headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" },
    });
  }
  try {
    const res = await route.fetch();
    await route.fulfill({ response: res, headers: { ...res.headers(), "access-control-allow-origin": "*" } });
  } catch {
    await route.abort();
  }
});

const results = [];
for (const r of routes) {
  const page = await ctx.newPage();
  const s = SESSIONS[r.role];
  if (s) {
    await page.addInitScript((v) => {
      localStorage.setItem(
        "ai-workbench-session",
        JSON.stringify({ userId: v.userId, organizationId: "org-001", role: v.role, accessToken: v.token, expiresAt: "2099-01-01T00:00:00.000Z" })
      );
    }, s);
  }
  try {
    await page.goto(WEB + r.path, { waitUntil: "networkidle", timeout: 45000 });
    await page.waitForTimeout(900);
    // 滚动一遍触发懒加载，再回到顶部
    await page.evaluate(async () => {
      const step = window.innerHeight * 0.8;
      for (let y = 0; y < document.body.scrollHeight; y += step) {
        window.scrollTo(0, y);
        await new Promise((res) => setTimeout(res, 60));
      }
      window.scrollTo(0, 0);
    });
    await page.waitForTimeout(300);
    const bad = await page.evaluate(probe);
    results.push({ route: r.path, role: r.role, slug: r.slug, count: bad.length, items: bad });
    console.log(`${String(bad.length).padStart(3)}  ${r.path}`);
  } catch (e) {
    console.log(`ERR ${r.path} :: ${String(e).slice(0, 80)}`);
    results.push({ route: r.path, role: r.role, slug: r.slug, count: -1, items: [], error: String(e).slice(0, 200) });
  }
  await page.close();
}

await browser.close();
// 分批模式：把本批结果合并进已有报告，未扫到的路由保留旧数据
let finalResults = results;
if (only.length && fs.existsSync(OUT)) {
  try {
    const old = JSON.parse(fs.readFileSync(OUT, "utf8"));
    const map = new Map(old.map((x) => [x.route, x]));
    for (const x of results) map.set(x.route, x);
    finalResults = old.map((x) => map.get(x.route) || x);
    for (const x of results) if (!finalResults.find((y) => y.route === x.route)) finalResults.push(x);
  } catch { /* 旧报告损坏就整份重写 */ }
}
fs.writeFileSync(OUT, JSON.stringify(finalResults, null, 2));

const hard = results.flatMap((r) => r.items.filter((i) => !i.risky).map((i) => ({ ...i, route: r.route })));
console.log(`\n=== 确定问题（纯色背景）总计 ${hard.length} 处 ===`);
const byRoute = {};
for (const h of hard) (byRoute[h.route] ||= []).push(h);
for (const [rt, items] of Object.entries(byRoute)) {
  console.log(`\n${rt}  (${items.length})`);
  const uniq = new Map();
  for (const i of items) {
    const k = i.sel + "|" + i.fg + "|" + i.bg;
    if (!uniq.has(k)) uniq.set(k, i);
  }
  for (const i of [...uniq.values()].slice(0, 8)) {
    console.log(`   ${i.cr}:1  ${i.size}px  ${i.fg} on ${i.bg}  「${i.text}」  ${i.sel.slice(0, 90)}`);
  }
}
