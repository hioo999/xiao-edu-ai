/**
 * hover/focus 态对比度审计：上一轮只扫默认态，交互态是盲区。
 *
 * 用法：
 *   cp docs/reviews/2026-11-22-ui-audit/tools/hover-audit.mjs apps/web/.ha.mjs
 *   cd apps/web && node .ha.mjs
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

// 从 globals.css 静态提取 hover 选择器，避免全量 hover（太慢）
const css = fs.readFileSync(path.join(process.cwd(), "app/globals.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const hoverSels = new Set();
for (const m of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
  const body = m[2];
  if (!/color|background/.test(body)) continue;
  for (const one of m[1].split(",")) {
    const s = one.trim().replace(/\s+/g, " ");
    if (!/:hover|:focus-visible/.test(s)) continue;
    // 目标元素是冒号前那段（复合选择器的最后一个）
    const base = s.split(/:hover|:focus-visible/)[0].trim();
    if (base && !base.includes("@")) hoverSels.add(base);
  }
}
console.log(`提取到 ${hoverSels.size} 个 hover 目标选择器`);

const probe = (sels) => {
  const parse = (s) => {
    const m = s && s.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const lin = (c) => { const v = c / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const lum = ({ r, g, b }) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  const ratio = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); };

  function bgOf(el) {
    let cur = el, acc = null, risky = false;
    while (cur) {
      const cs = getComputedStyle(cur);
      if (cs.backgroundImage && cs.backgroundImage !== "none") risky = true;
      const c = parse(cs.backgroundColor);
      if (c && c.a > 0) {
        acc = acc ? {
          r: c.r * c.a + acc.r * (1 - c.a),
          g: c.g * c.a + acc.g * (1 - c.a),
          b: c.b * c.a + acc.b * (1 - c.a),
        } : { r: c.r, g: c.g, b: c.b };
        if (c.a >= 0.999) break;
      }
      cur = cur.parentElement;
    }
    return { rgb: acc || { r: 255, g: 255, b: 255 }, risky };
  }

  const out = [];
  for (const sel of sels) {
    let els = [];
    try { els = [...document.querySelectorAll(sel)].slice(0, 4); } catch { continue; }
    for (const el of els) {
      const cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden") continue;
      const box = el.getBoundingClientRect();
      if (box.width < 2 || box.height < 2) continue;
      const direct = [...el.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim());
      if (!direct) continue;
      out.push({
        sel,
        text: el.textContent.trim().slice(0, 30),
        color: cs.color,
        bg: bgOf(el),
        size: parseFloat(cs.fontSize),
        weight: cs.fontWeight,
      });
    }
  }
  return out;
};

// 页面内 hover 后重新取值
const hoverProbe = (idx) => {
  const parse = (s) => {
    const m = s && s.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const lin = (c) => { const v = c / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const lum = ({ r, g, b }) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  const ratio = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); };
  function bgOf(el) {
    let cur = el, acc = null;
    while (cur) {
      const cs = getComputedStyle(cur);
      const c = parse(cs.backgroundColor);
      if (c && c.a > 0) {
        acc = acc ? {
          r: c.r * c.a + acc.r * (1 - c.a),
          g: c.g * c.a + acc.g * (1 - c.a),
          b: c.b * c.a + acc.b * (1 - c.a),
        } : { r: c.r, g: c.g, b: c.b };
        if (c.a >= 0.999) break;
      }
      cur = cur.parentElement;
    }
    return acc || { r: 255, g: 255, b: 255 };
  }
  const el = window.__haEls[idx];
  if (!el) return null;
  const cs = getComputedStyle(el);
  const fg = parse(cs.color);
  const bg = bgOf(el);
  const fgRgb = fg.a >= 0.999 ? fg : {
    r: fg.r * fg.a + bg.r * (1 - fg.a),
    g: fg.g * fg.a + bg.g * (1 - fg.a),
    b: fg.b * fg.a + bg.b * (1 - fg.a),
  };
  const size = parseFloat(cs.fontSize);
  const bold = parseInt(cs.fontWeight, 10) >= 700;
  const need = size >= 24 || (size >= 18.66 && bold) ? 3 : 4.5;
  return { color: cs.color, bg: `rgb(${Math.round(bg.r)},${Math.round(bg.g)},${Math.round(bg.b)})`, cr: Math.round(ratio(fgRgb, bg) * 100) / 100, need };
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

const results = [];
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
    const targets = await page.evaluate(probe, [...hoverSels]);
    const bad = [];
    for (let i = 0; i < targets.length; i++) {
      const t = targets[i];
      // 把元素挂到 window 上，用 index 引用
      await page.evaluate(({ sel, idx }) => {
        const els = [...document.querySelectorAll(sel)].slice(0, 4);
        window.__haEls = window.__haEls || [];
        window.__haEls[idx] = els.find((e) => [...e.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim())) || els[0];
      }, { sel: t.sel, idx: i });
      const handle = await page.evaluateHandle((idx) => window.__haEls[idx], i);
      const el = handle.asElement();
      if (!el) continue;
      try { await el.hover({ timeout: 2000 }); } catch { continue; }
      await page.waitForTimeout(120);
      const after = await page.evaluate(hoverProbe, i);
      if (after && after.cr < after.need) {
        bad.push({ sel: t.sel, text: t.text, normal: t.color, hover: after.color, bg: after.bg, cr: after.cr, need: after.need, risky: t.bg?.risky });
      }
      await page.mouse.move(0, 0);
      await page.waitForTimeout(40);
    }
    results.push({ route: r.path, count: bad.length, items: bad });
    console.log(`${String(bad.length).padStart(3)}  ${r.path}`);
  } catch (e) {
    console.log(`ERR ${r.path} :: ${String(e).slice(0, 70)}`);
    results.push({ route: r.path, count: -1, items: [], error: String(e).slice(0, 150) });
  }
  await page.close();
}

await browser.close();
fs.writeFileSync(path.join(TOOLS, "hover-report.json"), JSON.stringify(results, null, 2));
const total = results.reduce((n, r) => n + (r.count > 0 ? r.count : 0), 0);
console.log(`\n合计 hover 态对比度不足 ${total} 处`);
