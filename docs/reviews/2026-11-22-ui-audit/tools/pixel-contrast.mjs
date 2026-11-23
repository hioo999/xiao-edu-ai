/**
 * 像素级对比度复核：把「背景不可判定」的条目变成确定结论。
 *
 * 为什么需要它：contrast-audit 靠 getComputedStyle 反推背景色，一旦元素坐在
 * 渐变、半透明卡片（#fff 94%）、backdrop-filter 或伪元素画的底上，就算不出落点色，
 * 只能标 risky 交人工看。而本项目的卡片恰好大量是「半透明白 + 页面渐变」，
 * 于是成百条条目长期搁在 risky 里 —— 不判定 ≠ 没问题。
 *
 * 做法：把元素文字临时变透明，只截它自己那块像素，再从像素里取「实际背景」。
 * PNG 解码交给浏览器（canvas getImageData），不引第三方图像库。
 *
 * 判定口径（WCAG 1.4.3）：
 *   dominant  —— 出现最多的颜色（真正压在字下的底色）与文字色的对比度
 *   worst     —— 同一元素里对文字最不利的底色与文字色的对比度（渐变场景）
 *   dominant < need  → verdict: fail（确定问题）
 *   dominant ≥ need 且 worst < need → verdict: gradient（渐变跨过阈值，需人工看局部图）
 *   其余 → pass
 *
 * 用法（在 apps/web 下跑，需先起 API:8000 + next dev:3000）：
 *   rsync -a docs/reviews/2026-11-22-ui-audit/tools/ apps/web/.audit-run/
 *   cd apps/web && node .audit-run/pixel-contrast.mjs
 *   ROUTES="/agents,/share/xxx" 只跑几条；THEME=dark 测暗色。
 *
 * 输出：tools/pixel-report.json（附每条的 dominant / worst / 截图尺寸）
 */
import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

import { probe } from "./contrast-probe.mjs";

const API = "http://127.0.0.1:8000";
const WEB = "http://127.0.0.1:3000";
const TOOLS = path.resolve(process.cwd(), "../../docs/reviews/2026-11-22-ui-audit/tools");
const OUT = path.join(TOOLS, "pixel-report.json");
const THEME = process.env.THEME === "dark" ? "dark" : "light";
const ONLY = (process.env.ROUTES || "").split(",").map((x) => x.trim()).filter(Boolean);
const MAX_PER_ROUTE = Number(process.env.MAX_PER_ROUTE || 60);

const SESSIONS = {
  admin: { userId: "admin-ohliang", organizationId: "org-001", role: "platform_admin", accessToken: "review-admin-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
  teacher: { userId: "teacher-review", organizationId: "org-001", role: "teacher", accessToken: "review-teacher-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
  student: { userId: "student-002", organizationId: "org-001", role: "student", accessToken: "review-student-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
};

// 与 contrast-audit 同一份路由表：直接读它跑出来的报告，避免两处维护
const prev = JSON.parse(fs.readFileSync(path.join(TOOLS, "contrast-report.json"), "utf8"));
const routes = [];
for (const r of prev) {
  if (!routes.find((x) => x.route === r.route)) routes.push({ route: r.route, role: r.role });
}
const targets = ONLY.length ? routes.filter((x) => ONLY.includes(x.route)) : routes;

// 在页面里解码 PNG 并统计颜色分布
const pixelStats = async (b64) => {
  const img = new Image();
  img.src = "data:image/png;base64," + b64;
  await img.decode();
  const canvas = document.createElement("canvas");
  canvas.width = img.width;
  canvas.height = img.height;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(img, 0, 0);
  // 圆角按钮/圆形头像的四角露的是页面底色，不裁掉就会把白底算成「文字后面的最差底色」，
  // 把本来 8.9:1 的按钮误判成 1.1:1。裁掉四边 min(14px, 短边/4) 只留中间那块。
  const inset = Math.min(14, Math.floor(Math.min(canvas.width, canvas.height) / 4));
  const x0 = inset;
  const y0 = inset;
  const w = Math.max(1, canvas.width - inset * 2);
  const h = Math.max(1, canvas.height - inset * 2);
  const { data } = ctx.getImageData(x0, y0, w, h);
  const buckets = new Map();
  let n = 0;
  // 量化到 8 级，避免抗锯齿把同一底色拆成上万种
  for (let i = 0; i < data.length; i += 4) {
    if (data[i + 3] < 8) continue;
    const key = ((data[i] >> 3) << 10) | ((data[i + 1] >> 3) << 5) | (data[i + 2] >> 3);
    const cur = buckets.get(key) || { c: 0, r: 0, g: 0, b: 0 };
    cur.c += 1;
    cur.r += data[i];
    cur.g += data[i + 1];
    cur.b += data[i + 2];
    buckets.set(key, cur);
    n += 1;
  }
  if (!n) return null;
  const list = [...buckets.values()].map((v) => ({ n: v.c, r: Math.round(v.r / v.c), g: Math.round(v.g / v.c), b: Math.round(v.b / v.c) }));
  list.sort((x, y) => y.n - x.n);
  return { w, h, n, list: list.slice(0, 24) };
};

const srgb = (v) => {
  const x = v / 255;
  return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
};
const lum = (c) => 0.2126 * srgb(c.r) + 0.7152 * srgb(c.g) + 0.0722 * srgb(c.b);
const ratio = (a, b) => {
  const la = lum(a);
  const lb = lum(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
};
const parseColor = (s) => {
  const m = s && s.match(/rgba?\(([^)]+)\)/);
  if (!m) return null;
  const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number);
  return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
};

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
await context.route(`${API}/**`, async (route) => {
  if (route.request().method() === "OPTIONS") {
    return route.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" } });
  }
  try {
    const response = await route.fetch();
    await route.fulfill({ response, headers: { ...response.headers(), "access-control-allow-origin": "*" } });
  } catch {
    await route.abort();
  }
});

const results = [];
for (const target of targets) {
  const page = await context.newPage();
  await page.addInitScript((payload) => {
    if (payload.session) window.localStorage.setItem("ai-workbench-session", JSON.stringify(payload.session));
    else window.localStorage.removeItem("ai-workbench-session");
    window.localStorage.setItem("admin-theme", payload.theme);
  }, { session: SESSIONS[target.role] ?? null, theme: THEME });
  try {
    await page.goto(WEB + target.route, { waitUntil: "networkidle", timeout: 45000 });
    await page.waitForTimeout(700);
    const items = await page.evaluate(probe);
    const risky = items.filter((x) => x.risky).slice(0, MAX_PER_ROUTE);
    if (!risky.length) {
      console.log(`   -  ${target.route} 无需复核`);
      results.push({ route: target.route, theme: THEME, checked: 0, items: [] });
      await page.close();
      continue;
    }
    const routeItems = [];
    for (const item of risky) {
      const need = item.need;
      const fg = parseColor(item.fg);
      if (!fg) continue;
      const handle = page.locator(`[data-uia="${item.uia}"]`).first();
      let shot = null;
      try {
        await handle.scrollIntoViewIfNeeded({ timeout: 3000 });
        // 只把「这颗元素自己的文字」藏掉，子元素/图标保留——背景才是我们要的
        await handle.evaluate((el) => { el.dataset.uiaColor = el.style.color; el.style.color = "transparent"; });
        shot = await handle.screenshot({ timeout: 5000 });
        await handle.evaluate((el) => { el.style.color = el.dataset.uiaColor || ""; delete el.dataset.uiaColor; });
      } catch {
        shot = null;
      }
      if (!shot) {
        routeItems.push({ ...item, verdict: "unmeasured", reason: "截图失败（可能被遮挡或尺寸为 0）" });
        continue;
      }
      const stats = await page.evaluate(pixelStats, shot.toString("base64"));
      if (!stats) {
        routeItems.push({ ...item, verdict: "unmeasured", reason: "像素为空" });
        continue;
      }
      // 文字色可能是半透明，用出现最多的底色做底来合成
      const dominant = stats.list[0];
      const fgSolid = fg.a >= 0.999 ? fg : {
        r: fg.r * fg.a + dominant.r * (1 - fg.a),
        g: fg.g * fg.a + dominant.g * (1 - fg.a),
        b: fg.b * fg.a + dominant.b * (1 - fg.a),
      };
      const dominantCr = ratio(fgSolid, dominant);
      // 渐变/图案：取像素里对文字最不利的那一档
      let worstCr = dominantCr;
      for (const bucket of stats.list) {
        const cr = ratio(fgSolid, bucket);
        if (cr < worstCr) worstCr = cr;
      }
      const verdict = dominantCr < need ? "fail" : worstCr < need ? "gradient" : "pass";
      routeItems.push({
        ...item,
        pixels: { w: stats.w, h: stats.h, dominant: `rgb(${dominant.r},${dominant.g},${dominant.b})` },
        dominantCr: Math.round(dominantCr * 100) / 100,
        worstCr: Math.round(worstCr * 100) / 100,
        verdict,
      });
    }
    const fails = routeItems.filter((x) => x.verdict === "fail").length;
    const grads = routeItems.filter((x) => x.verdict === "gradient").length;
    console.log(`${String(fails).padStart(3)} fail / ${String(grads).padStart(3)} gradient  (复核 ${routeItems.length})  ${target.route}`);
    results.push({ route: target.route, theme: THEME, checked: routeItems.length, items: routeItems });
  } catch (e) {
    console.log(`ERR ${target.route} :: ${String(e).slice(0, 90)}`);
    results.push({ route: target.route, theme: THEME, checked: -1, items: [], error: String(e).slice(0, 200) });
  }
  await page.close();
}

await browser.close();
// 分批跑时按路由合并，别让局部复测把整份报告冲掉
let final = results;
if (ONLY.length && fs.existsSync(OUT)) {
  try {
    const old = JSON.parse(fs.readFileSync(OUT, "utf8"));
    const byRoute = new Map(results.map((x) => [x.route, x]));
    final = old.map((x) => byRoute.get(x.route) || x);
    for (const x of results) if (!final.find((y) => y.route === x.route)) final.push(x);
  } catch { /* 旧报告坏了就整份重写 */ }
}
fs.writeFileSync(OUT, JSON.stringify(final, null, 2));

const all = results.flatMap((r) => r.items.map((i) => ({ ...i, route: r.route })));
const fails = all.filter((x) => x.verdict === "fail");
const grads = all.filter((x) => x.verdict === "gradient");
const unmeasured = all.filter((x) => x.verdict === "unmeasured");
console.log(`\n=== 复核 ${all.length} 条：fail ${fails.length} · gradient ${grads.length} · 未测 ${unmeasured.length} ===`);
for (const f of fails.slice(0, 40)) {
  console.log(`  ${f.route}  ${f.dominantCr}:1 (最差 ${f.worstCr})  ${f.size}px  「${f.text.slice(0, 20)}」  ${f.fg} on ${f.pixels?.dominant}`);
}
console.log(`\n报告：${OUT}`);
