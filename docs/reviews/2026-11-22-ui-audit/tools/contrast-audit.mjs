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

const probe = () => {
  const parse = (s) => {
    const m = s && s.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const lin = (c) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  };
  const lum = ({ r, g, b }) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  const ratio = (a, b) => {
    const la = lum(a), lb = lum(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  };

  function bgChain(el) {
    const layers = [];
    let risky = false;
    let node = el;
    while (node && node.nodeType === 1) {
      const cs = getComputedStyle(node);
      if (cs.backgroundImage !== "none") risky = true;
      const c = parse(cs.backgroundColor);
      if (c && c.a > 0.002) {
        layers.push(c);
        if (c.a >= 0.999) break;
      }
      node = node.parentElement;
    }
    if (!layers.length) return { rgb: { r: 244, g: 250, b: 253 }, risky, known: false };
    let acc = { ...layers[layers.length - 1] };
    if (acc.a < 0.999) acc = { ...acc, a: 1 };
    for (let i = layers.length - 2; i >= 0; i--) {
      const l = layers[i];
      acc = {
        r: l.r * l.a + acc.r * (1 - l.a),
        g: l.g * l.a + acc.g * (1 - l.a),
        b: l.b * l.a + acc.b * (1 - l.a),
        a: 1,
      };
    }
    return { rgb: acc, risky, known: true };
  }

  function sel(el) {
    const parts = [];
    let n = el;
    for (let i = 0; i < 4 && n && n.nodeType === 1; i++) {
      let s = n.tagName.toLowerCase();
      if (n.className && typeof n.className === "string") {
        const cls = n.className.trim().split(/\s+/).slice(0, 3).join(".");
        if (cls) s += "." + cls;
      }
      parts.unshift(s);
      n = n.parentElement;
    }
    return parts.join(" > ");
  }

  const out = [];
  const all = document.querySelectorAll("body *");
  for (const el of all) {
    // 只处理直接包含文本的元素
    const direct = [...el.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim().length > 0);
    if (!direct) continue;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") continue;
    if (parseFloat(cs.opacity) < 0.15) continue;
    const box = el.getBoundingClientRect();
    if (box.width < 2 || box.height < 2) continue;
    if (box.bottom < 0 || box.top > window.innerHeight * 12) continue;
    const fg = parse(cs.color);
    if (!fg || fg.a < 0.3) continue;
    const text = el.textContent.trim().slice(0, 40);
    if (!text) continue;

    const bg = bgChain(el);
    const fgRgb = fg.a >= 0.999 ? fg : {
      r: fg.r * fg.a + bg.rgb.r * (1 - fg.a),
      g: fg.g * fg.a + bg.rgb.g * (1 - fg.a),
      b: fg.b * fg.a + bg.rgb.b * (1 - fg.a),
    };
    const cr = ratio(fgRgb, bg.rgb);
    const size = parseFloat(cs.fontSize);
    const bold = parseInt(cs.fontWeight, 10) >= 700;
    const large = size >= 24 || (size >= 18.66 && bold);
    const need = large ? 3 : 4.5;
    if (cr >= need) continue;
    out.push({
      sel: sel(el),
      text,
      fg: cs.color,
      bg: `rgb(${Math.round(bg.rgb.r)},${Math.round(bg.rgb.g)},${Math.round(bg.rgb.b)})`,
      cr: Math.round(cr * 100) / 100,
      need,
      size,
      risky: bg.risky,
    });
  }
  return out;
};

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
