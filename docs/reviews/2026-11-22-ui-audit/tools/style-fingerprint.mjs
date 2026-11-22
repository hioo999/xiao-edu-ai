/**
 * 计算样式指纹：为每个路由的每个元素记录一批关键计算样式，用于「删除死 CSS」前后的零差异比对。
 *
 * 用法（需先起本地 API:8000 与 next dev:3000）：
 *   cp docs/reviews/2026-11-22-ui-audit/tools/style-fingerprint.mjs apps/web/.fp.mjs
 *   cd apps/web && node .fp.mjs before   # 生成 style-fingerprint-before.json
 *   cd apps/web && node .fp.mjs after    # 生成 style-fingerprint-after.json
 *   cd apps/web && node .fp.mjs diff     # 比对两份，退出码非 0 表示有差异
 *
 * 指纹只取「会被人看到的」属性，避免无关差异（如 transition 时序）干扰。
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

const PROPS = [
  "color",
  "backgroundColor",
  "backgroundImage",
  "borderTopColor",
  "borderTopWidth",
  "borderTopStyle",
  "borderRadius",
  "boxShadow",
  "fontSize",
  "fontWeight",
  "fontFamily",
  "lineHeight",
  "letterSpacing",
  "opacity",
  "display",
  "visibility",
  "textTransform",
  "paddingTop",
  "paddingLeft",
  "minHeight",
  "textDecorationColor",
  "outlineColor",
  "outlineWidth",
];

// 采集函数（在页面内执行）
const probe = (props) => {
  const sig = {};
  const walk = (el, p) => {
    for (let i = 0; i < el.children.length; i++) {
      const c = el.children[i];
      const key = `${p}>${c.tagName.toLowerCase()}:${i}`;
      const cs = getComputedStyle(c);
      // 完全不可见的元素不参与比对（避免 display:none 内部差异噪音）
      if (cs.display === "none" || cs.visibility === "hidden") {
        sig[key] = "HIDDEN";
      } else {
        sig[key] = props.map((k) => cs[k]).join("|");
      }
      walk(c, key);
    }
  };
  walk(document.body, "body");
  return sig;
};

const mode = process.argv[2] || "before";

if (mode === "diff") {
  const a = JSON.parse(fs.readFileSync(path.join(TOOLS, "style-fingerprint-before.json"), "utf8"));
  const b = JSON.parse(fs.readFileSync(path.join(TOOLS, "style-fingerprint-after.json"), "utf8"));
  let diffs = 0;
  const report = [];
  for (const route of Object.keys(a)) {
    const ra = a[route] || {};
    const rb = b[route] || {};
    const keys = new Set([...Object.keys(ra), ...Object.keys(rb)]);
    const rd = [];
    for (const k of keys) {
      if (ra[k] !== rb[k]) {
        rd.push({ el: k, before: ra[k], after: rb[k] });
      }
    }
    if (rd.length) {
      diffs += rd.length;
      report.push({ route, count: rd.length, items: rd.slice(0, 30) });
    }
  }
  console.log(diffs === 0 ? "✅ 零差异：删除的规则没有任何可见影响" : `❌ 差异 ${diffs} 处`);
  for (const r of report) {
    console.log(`\n--- ${r.route} (${r.count}) ---`);
    for (const it of r.items) console.log(`  ${it.el}\n    before: ${it.before}\n    after:  ${it.after}`);
  }
  fs.writeFileSync(path.join(TOOLS, "style-fingerprint-diff.json"), JSON.stringify(report, null, 2));
  process.exit(diffs === 0 ? 0 : 1);
}

// 采集模式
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

const out = {};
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
    await page.waitForTimeout(600);
    await page.evaluate(async () => {
      const step = window.innerHeight * 0.9;
      for (let y = 0; y < document.body.scrollHeight; y += step) {
        window.scrollTo(0, y);
        await new Promise((res) => setTimeout(res, 50));
      }
      window.scrollTo(0, 0);
    });
    await page.waitForTimeout(250);
    out[r.path] = await page.evaluate(probe, PROPS);
    console.log(`${Object.keys(out[r.path]).length}\t${r.path}`);
  } catch (e) {
    console.log(`ERR ${r.path} :: ${String(e).slice(0, 70)}`);
    out[r.path] = { __error: String(e).slice(0, 200) };
  }
  await page.close();
}

await browser.close();
const f = path.join(TOOLS, `style-fingerprint-${mode}.json`);
fs.writeFileSync(f, JSON.stringify(out, null, 1));
const total = Object.values(out).reduce((n, o) => n + Object.keys(o).length, 0);
console.log(`\n写入 ${f}\n${Object.keys(out).length} 路由 / ${total} 元素`);
