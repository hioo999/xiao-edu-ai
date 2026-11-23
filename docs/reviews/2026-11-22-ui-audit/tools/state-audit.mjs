/**
 * 条件渲染态审查：专扫「本地默认打不开」的三种状态。
 *
 * 为什么单独一支脚本：主审计（screenshot-audit / contrast-audit）走的是「冷启动进页」，
 * 空态页面再漂亮也证明不了满班列表、有消息的对话、分享落地页没问题。
 * 这三处的数据要真实存在才渲染，所以先按 seed-review-states.py 造数，再用本脚本抓。
 *
 * 用法（在 apps/web 下跑，需先起 API:8000 + next dev:3000）：
 *   rsync -a docs/reviews/2026-11-22-ui-audit/tools/ apps/web/.audit-run/
 *   cd apps/web && node .audit-run/state-audit.mjs
 *
 * 环境变量：
 *   SHARE_TOKEN  分享页 token，默认取 seed 脚本生成的演示链接
 *   THEME        light | dark，默认 light
 *
 * 输出：shots/states/*.png + state-report.json（布局指标 + 对比度明细）
 */
import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

import { probe } from "./contrast-probe.mjs";
import { metrics as metricsProbe } from "./layout-metrics.mjs";

const API = "http://127.0.0.1:8000";
const WEB = "http://127.0.0.1:3000";
const TOOLS = path.resolve(process.cwd(), "../../docs/reviews/2026-11-22-ui-audit/tools");
const SHOTS = path.join(TOOLS, "..", "shots", "states");
const OUT = path.join(TOOLS, "state-report.json");
const THEME = process.env.THEME === "dark" ? "dark" : "light";
const SHARE_TOKEN = process.env.SHARE_TOKEN || "pW1o058QN-wDE4k4fYgq6wwk";

const SESSIONS = {
  admin: { userId: "admin-ohliang", organizationId: "org-001", role: "platform_admin", accessToken: "review-admin-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
  teacher: { userId: "teacher-review", organizationId: "org-001", role: "teacher", accessToken: "review-teacher-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
  student: { userId: "student-002", organizationId: "org-001", role: "student", accessToken: "review-student-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
};

const STATES = [
  { slug: "classroom-full", role: "teacher", path: "/teacher/classroom", note: "满班：30 人在线，含需要帮助/已进入辅导" },
  {
    slug: "agents-chat",
    role: "student",
    path: "/agents",
    note: "有历史消息的对话",
    // 智能体不是点卡片进入，而是下拉选择（select[aria-label]），选中即触发 choose()
    setup: async (page) => {
      const select = page.locator('select[aria-label="选择已保存智能体"]');
      await select.waitFor({ state: "attached", timeout: 15000 });
      await page.waitForFunction(() => document.querySelectorAll('select[aria-label="选择已保存智能体"] option').length > 1, null, { timeout: 15000 });
      const value = await select.evaluate((el) => Array.from(el.options).find((o) => o.value)?.value ?? "");
      if (!value) throw new Error("没有已保存的智能体，先跑 seed-review-states.py");
      await select.selectOption(value);
      await page.waitForTimeout(900);
    },
  },
  { slug: "share", role: "anon", path: `/share/${SHARE_TOKEN}`, note: "公开分享落地页" },
];

const VIEWPORTS = [
  { width: 1440, height: 900, tag: "desk" },
  { width: 390, height: 844, tag: "mob" },
];

fs.mkdirSync(SHOTS, { recursive: true });

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });

// 给跨源 API 补 CORS，等价线上 nginx 的 /api 反代
await context.route(`${API}/**`, async (route) => {
  if (route.request().method() === "OPTIONS") {
    return route.fulfill({
      status: 204,
      headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" },
    });
  }
  try {
    const response = await route.fetch();
    await route.fulfill({ response, headers: { ...response.headers(), "access-control-allow-origin": "*" } });
  } catch {
    await route.abort();
  }
});

const report = [];
for (const state of STATES) {
  const page = await context.newPage();
  const consoleErrors = [];
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text().slice(0, 200)); });
  await page.addInitScript((payload) => {
    if (payload.session) window.localStorage.setItem("ai-workbench-session", JSON.stringify(payload.session));
    else window.localStorage.removeItem("ai-workbench-session");
    // 固定主题，否则上一页切换过的暗色会污染后面的采集（踩过这个坑）
    window.localStorage.setItem("admin-theme", payload.theme);
  }, { session: SESSIONS[state.role] ?? null, theme: THEME });

  const items = [];
  for (const vp of VIEWPORTS) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    let status = 0;
    try {
      const res = await page.goto(WEB + state.path, { waitUntil: "networkidle", timeout: 45000 });
      status = res?.status() ?? 0;
    } catch {
      status = -1;
    }
    await page.waitForTimeout(700);
    let setupError = "";
    if (state.setup) {
      try { await state.setup(page); } catch (e) { setupError = String(e).slice(0, 200); }
    }
    await page.screenshot({ path: path.join(SHOTS, `${state.slug}-${vp.tag}.png`), fullPage: true });
    const metrics = await page.evaluate(metricsProbe);
    const contrast = await page.evaluate(probe);
    items.push({ vp: vp.tag, status, setupError, ...metrics, contrast });
    console.log(`${String(contrast.filter((c) => !c.risky).length).padStart(3)} 硬问题  ${state.slug}-${vp.tag}  ${metrics.tinyTargets.length} 小点击区`);
  }
  report.push({ slug: state.slug, note: state.note, path: state.path, role: state.role, consoleErrors: [...new Set(consoleErrors)].slice(0, 6), items });
  await page.close();
}

await browser.close();
fs.writeFileSync(OUT, JSON.stringify(report, null, 2));

console.log("\n=== 确定问题（纯色背景，可判定） ===");
for (const r of report) {
  for (const item of r.items) {
    for (const c of item.contrast.filter((x) => !x.risky)) {
      console.log(`${item.vp}  ${c.cr}:1  ${c.size}px  「${c.text}」  ${c.sel.slice(0, 80)}`);
    }
  }
}
console.log(`\n报告：${OUT}\n截图：${SHOTS}`);
