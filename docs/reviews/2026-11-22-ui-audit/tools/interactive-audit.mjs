/**
 * 交互态审计：把抽屉、弹窗、tab、展开面板全部点开，在「非默认态」上做两件事
 *
 *   1. 采 class 全集 —— 验证上一轮判死的 193 个 class 里，有没有其实要交互才出现的（误删）
 *   2. 算文字对比度 —— 默认态扫描覆盖不到的盲区（抽屉内文字、disabled 态、tab 选中态）
 *
 * 前提：API 指向评审库副本（/tmp/review-platform.db），点击造成的写入可丢弃。
 *
 * 用法：cp 到 apps/web 下执行 node <file> [--routes=/a,/b] [--max-clicks=20]
 */
import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const API = "http://127.0.0.1:8000";
const WEB = "http://127.0.0.1:3000";
const TOOLS = path.resolve(process.cwd(), "../../docs/reviews/2026-11-22-ui-audit/tools");

const arg = (k, d) => {
  const hit = process.argv.find((a) => a.startsWith(`--${k}=`));
  return hit ? hit.split("=").slice(1).join("=") : d;
};
const MAX_CLICKS = Number(arg("max-clicks", "18"));
const THEME = arg("theme", "light"); // light | dark：固定主题，避免点开关污染后续路由

const SESSIONS = {
  admin: { userId: "admin-ohliang", role: "platform_admin", token: "review-admin-token-0001" },
  teacher: { userId: "teacher-review", role: "teacher", token: "review-teacher-token-0001" },
  student: { userId: "student-002", role: "student", token: "review-student-token-0001" },
};

/** 会写库或跳走的操作，一律不点 */
const DANGER = [
  "删除", "移除", "清空", "退出", "注销", "登出", "发布", "提交", "支付", "付款",
  "重置", "停用", "下架", "解绑", "撤回", "取消发布", "重新生成", "开始生成", "立即生成",
  "导出", "下载", "上传", "同步", "推送", "购买", "报名", "发送", "邀请", "复制",
];

/** 在页面里跑：收集 class + 检查对比度 */
const probe = () => {
  const cls = new Set();
  for (const el of document.querySelectorAll("*")) for (const c of el.classList) cls.add(c);

  // ---- 对比度 ----
  const parse = (s) => {
    if (!s) return null;
    const m = s.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[,\s/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const lum = ({ r, g, b }) => {
    const f = (c) => {
      const v = c / 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const mix = (fg, bg) => ({
    r: fg.r * fg.a + bg.r * (1 - fg.a),
    g: fg.g * fg.a + bg.g * (1 - fg.a),
    b: fg.b * fg.a + bg.b * (1 - fg.a),
    a: 1,
  });
  const ratio = (a, b) => {
    const la = lum(a), lb = lum(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  };

  /**
   * 向上逐层混色求背景。
   * risky = 链上有渐变/图片底或 backdrop-filter —— 玻璃皮肤下 backdrop 取的是背后
   * 兄弟元素的内容，祖先链算不出来，这类结论不可信，只能标记后排除。
   */
  const bgOf = (el) => {
    let acc = null;
    let risky = false;
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const cs = getComputedStyle(n);
      const darkMode = document.documentElement.dataset.adminTheme === "dark";
      const hasImage = cs.backgroundImage && cs.backgroundImage !== "none";
      const hasBackdrop = cs.backdropFilter && cs.backdropFilter !== "none";
      const solidBg = parse(cs.backgroundColor);
      /* backdrop-filter 取的是背后兄弟元素的内容，祖先链算不出，永远不可判定。
         渐变底分两种：自身还有不透明背景色（.admin-shell 的 #08100e 打底）→ 可信；
         背景完全靠渐变撑（.admin-tabs .is-active 的白字压森林绿）→ 不可判定。
         亮色下渐变多为浅色柔光，一律保守标 risky。 */
      if (hasBackdrop) risky = true;
      else if (hasImage) {
        if (!solidBg || solidBg.a < 0.999) risky = true;
        else if (!darkMode) risky = true;
      }
      const bg = parse(cs.backgroundColor);
      if (bg && bg.a > 0.002) {
        acc = acc ? mix(acc, bg) : bg;
        if (acc.a >= 0.999) break;
      }
    }
    /* portal 元素（抽屉/toast）的祖先链不含 .admin-shell，混不到深色底；
       暗色下用 --adm-bg 兜底，否则会算成白底得出假结论 */
    const dark = document.documentElement.dataset.adminTheme === "dark";
    const base = dark ? { r: 11, g: 17, b: 16, a: 1 } : { r: 255, g: 255, b: 255, a: 1 };
    const rgb = acc ? mix(acc, base) : base;
    return { rgb, risky };
  };

  const issues = [];
  const seen = new Set();
  for (const el of document.querySelectorAll("body *")) {
    if (el.closest("script,style,nextjs-portal,noscript")) continue;
    const txt = (el.textContent || "").trim();
    if (!txt) continue;
    // 只统计数据自己承载的文字（排除纯容器，避免重复计数）
    let ownsText = false;
    for (const n of el.childNodes) if (n.nodeType === 3 && n.textContent.trim()) { ownsText = true; break; }
    if (!ownsText) continue;

    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.opacity === "0") continue;

    const color = parse(cs.color);
    if (!color) continue;
    const { rgb: bg, risky } = bgOf(el);

    const fg = color.a < 1 ? mix(color, bg) : color;
    const cr = ratio(fg, bg);
    const fs = parseFloat(cs.fontSize);
    const bold = Number(cs.fontWeight) >= 700;
    const large = fs >= 24 || (fs >= 18.66 && bold);
    const need = large ? 3 : 4.5;
    if (cr >= need) continue;

    const key = `${Math.round(r.top)}|${txt.slice(0, 16)}|${cs.color}`;
    if (seen.has(key)) continue;
    seen.add(key);
    issues.push({
      text: txt.slice(0, 28),
      sel: (el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/).join(".") : el.tagName.toLowerCase()).slice(0, 60),
      cr: Number(cr.toFixed(2)),
      need,
      risky,
      color: cs.color,
      bg: `rgb(${Math.round(bg.r)},${Math.round(bg.g)},${Math.round(bg.b)})`,
      fs: Math.round(fs),
    });
  }

  const doc = document.documentElement;
  return {
    classes: [...cls],
    issues,
    overflowX: Math.max(0, doc.scrollWidth - doc.clientWidth),
  };
};

const prev = JSON.parse(fs.readFileSync(path.join(TOOLS, "audit-report.json"), "utf8"));
let routes = [];
for (const r of prev) {
  if (r.vp !== "desk") continue;
  if (!routes.find((x) => x.path === r.routePath)) routes.push({ path: r.routePath, role: r.role });
}
const only = arg("routes", "");
if (only) {
  const keep = new Set(only.split(",").map((s) => s.trim()).filter(Boolean));
  routes = routes.filter((r) => keep.has(r.path));
}

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
await ctx.route(`${API}/**`, async (route) => {
  if (route.request().method() === "OPTIONS") {
    return route.fulfill({
      status: 204,
      headers: {
        "access-control-allow-origin": "*",
        "access-control-allow-headers": "*",
        "access-control-allow-methods": "*",
      },
    });
  }
  try {
    const res = await route.fetch();
    await route.fulfill({ response: res, headers: { ...res.headers(), "access-control-allow-origin": "*" } });
  } catch {
    await route.abort();
  }
});

const baseClasses = new Set();
const newClasses = new Map(); // class -> [route + trigger]
const allIssues = new Map(); // key -> 首次出现的记录（避免每次点击重复累积）
const pushIssues = (route, state, list) => {
  for (const it of list) {
    const k = `${route}|${it.sel}|${it.text}|${it.color}`;
    if (!allIssues.has(k)) allIssues.set(k, { route, state, ...it });
  }
};

for (const r of routes) {
  const page = await ctx.newPage();
  const s = SESSIONS[r.role];
  if (s) {
    await page.addInitScript((v) => {
      localStorage.setItem("admin-theme", v.theme);
      localStorage.setItem(
        "ai-workbench-session",
        JSON.stringify({
          userId: v.userId,
          organizationId: "org-001",
          role: v.role,
          accessToken: v.token,
          expiresAt: "2099-01-01T00:00:00.000Z",
        })
      );
    }, { ...s, theme: THEME });
  }

  try {
    await page.goto(WEB + r.path, { waitUntil: "networkidle", timeout: 45000 });
    await page.waitForTimeout(400);

    // 默认态先收一遍
    const first = await page.evaluate(probe);
    for (const c of first.classes) baseClasses.add(c);
    pushIssues(r.path, "默认态", first.issues);

    // 找可点元素：只认 button/role=button/role=tab/summary，不碰链接（会跳页）
    const handles = await page.$$(
      'button:not([disabled]), [role="button"]:not([aria-disabled="true"]), [role="tab"], summary'
    );

    let clicked = 0;
    const visited = new Set();
    for (const h of handles) {
      if (clicked >= MAX_CLICKS) break;
      let label = "";
      try {
        label = (await h.innerText({ timeout: 800 }))?.trim().slice(0, 20) || "";
      } catch {
        continue;
      }
      if (!label || visited.has(label)) continue;
      if (DANGER.some((d) => label.includes(d))) continue;
      const cls = (await h.getAttribute("class").catch(() => "")) || "";
      if (cls.includes("admin-theme-toggle")) continue; // 主题固定，不让开关翻
      visited.add(label);

      const urlBefore = page.url();
      try {
        await h.click({ timeout: 1500, noWaitAfter: true });
      } catch {
        continue;
      }
      clicked++;
      await page.waitForTimeout(320);

      // 点了之后可能整页跳走
      if (page.url() !== urlBefore) {
        await page.goto(urlBefore, { waitUntil: "networkidle", timeout: 20000 }).catch(() => {});
        await page.waitForTimeout(250);
        continue;
      }

      const snap = await page.evaluate(probe);
      for (const c of snap.classes) {
        if (!baseClasses.has(c) && !newClasses.has(c)) {
          newClasses.set(c, [`${r.path} · 「${label}」`]);
        } else if (newClasses.has(c) && !newClasses.get(c).includes(`${r.path} · 「${label}」`)) {
          newClasses.get(c).push(`${r.path} · 「${label}」`);
        }
      }
      pushIssues(r.path, `点击「${label}」后`, snap.issues);

      // 收拾现场：Esc 关抽屉/弹窗
      await page.keyboard.press("Escape").catch(() => {});
      await page.waitForTimeout(120);
    }

    console.log(`ok  ${String(clicked).padStart(2)} clicks  ${r.path}`);
  } catch (e) {
    console.log(`ERR ${r.path} :: ${String(e).slice(0, 70)}`);
  }
  await page.close();
}

await browser.close();

// 对比死名单：误删候选
const deadPath = "/tmp/dead-final.json";
const dead = fs.existsSync(deadPath) ? new Set(JSON.parse(fs.readFileSync(deadPath, "utf8"))) : new Set();
const killed = [...newClasses.keys()].filter((c) => dead.has(c));

const issueList = [...allIssues.values()];
const hard = issueList.filter((i) => !i.risky);
const riskyOnes = issueList.filter((i) => i.risky);

/* 分批跑时合并已有结果（键去重），单批失败不会毁掉前面的战果 */
const outPath = path.join(TOOLS, `interactive-report-${THEME}.json`);
let merged = { baseClassCount: 0, newClassCount: 0, newClasses: {}, deadButRendered: [], issues: [], hardIssues: [] };
if (fs.existsSync(outPath)) {
  try {
    const old = JSON.parse(fs.readFileSync(outPath, "utf8"));
    merged = { ...merged, ...old };
    merged.newClasses = { ...(old.newClasses || {}) };
    merged.issues = old.issues || [];
    merged.deadButRendered = old.deadButRendered || [];
  } catch {}
}

const ranRoutes = new Set(routes.map((r) => r.path));
const keptIssues = (merged.issues || []).filter((it) => !ranRoutes.has(it.route));
const mergedClasses = { ...merged.newClasses, ...Object.fromEntries(newClasses.entries()) };
const mergedIssues = new Map();
for (const it of [...keptIssues, ...issueList]) {
  const k = `${it.route}|${it.sel}|${it.text}|${it.color}`;
  if (!mergedIssues.has(k)) mergedIssues.set(k, it);
}
const allMerged = [...mergedIssues.values()];
const out = {
  baseClassCount: Math.max(merged.baseClassCount || 0, baseClasses.size),
  newClassCount: Object.keys(mergedClasses).length,
  newClasses: Object.fromEntries(Object.entries(mergedClasses).sort()),
  deadButRendered: killed.map((c) => ({ class: c, seenAt: newClasses.get(c) })),
  issues: allMerged,
  hardIssues: allMerged.filter((i) => !i.risky),
};
fs.writeFileSync(outPath, JSON.stringify(out, null, 1));

console.log(`\n默认态 class ${baseClasses.size} 个；交互后新增 ${newClasses.size} 个`);
console.log(`判定为死但交互态真出现了：${killed.length} 个`);
if (killed.length) for (const c of killed) console.log(`  !! .${c}  ← ${newClasses.get(c).join(" / ")}`);
console.log(`交互态对比度：确定性 ${hard.length} 条 / 背景不可判定(risky) ${riskyOnes.length} 条`);
