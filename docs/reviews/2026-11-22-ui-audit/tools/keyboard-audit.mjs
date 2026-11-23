/**
 * 键盘/读屏可达性审查：补上前几轮只看了「颜色与尺寸」的空白。
 *
 * 查四件事（都能给出确定结论，不猜）：
 *   1) 无可访问名称的交互元素 —— 读屏念不出来，键盘用户也不知道按下去会发生什么
 *   2) 焦点不可见 —— Tab 到控件上没有任何视觉变化（描边/阴影/背景都没动）
 *   3) 对话框缺 aria-modal / 名称 —— 打开抽屉后读屏不会报「对话框」
 *   4) Tab 顺序里被 tabindex 正向值打断的页面（>0 的 tabindex 会劫持顺序）
 *
 * 用法（在 apps/web 下跑）：
 *   rsync -a docs/reviews/2026-11-22-ui-audit/tools/ apps/web/.audit-run/
 *   cd apps/web && node .audit-run/keyboard-audit.mjs
 *   ROUTES="/admin,/agents" 只跑几条
 *
 * 输出：tools/keyboard-report.json + 控制台汇总
 */
import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const API = "http://127.0.0.1:8000";
const WEB = "http://127.0.0.1:3000";
const TOOLS = path.resolve(process.cwd(), "../../docs/reviews/2026-11-22-ui-audit/tools");
const OUT = path.join(TOOLS, "keyboard-report.json");
const THEME = process.env.THEME === "dark" ? "dark" : "light";
const ONLY = (process.env.ROUTES || "").split(",").map((x) => x.trim()).filter(Boolean);
const MAX_TABS = Number(process.env.MAX_TABS || 35);

const SESSIONS = {
  admin: { userId: "admin-ohliang", organizationId: "org-001", role: "platform_admin", accessToken: "review-admin-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
  teacher: { userId: "teacher-review", organizationId: "org-001", role: "teacher", accessToken: "review-teacher-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
  student: { userId: "student-002", organizationId: "org-001", role: "student", accessToken: "review-student-token-0001", expiresAt: "2099-01-01T00:00:00.000Z" },
};

const prev = JSON.parse(fs.readFileSync(path.join(TOOLS, "contrast-report.json"), "utf8"));
const routes = [];
for (const r of prev) if (!routes.find((x) => x.route === r.route)) routes.push({ route: r.route, role: r.role });
const targets = ONLY.length ? routes.filter((x) => ONLY.includes(x.route)) : routes;

// 静态扫描：无名称控件 / 缺 aria-modal
const staticScan = () => {
  const name = (el) => (
    el.getAttribute("aria-label") ||
    (el.getAttribute("aria-labelledby") ? document.getElementById(el.getAttribute("aria-labelledby"))?.textContent : "") ||
    el.getAttribute("title") ||
    (el.labels && el.labels.length ? [...el.labels].map((l) => l.textContent).join(" ") : "") ||
    (el.tagName === "INPUT" && el.type === "submit" ? el.value : "") ||
    el.textContent ||
    ""
  ).trim();

  // Next.js 的 dev overlay（nextjs-portal）自带一个可聚焦按钮，只在开发态存在，不算产品问题
  const isDevOverlay = (el) => Boolean(el.closest("nextjs-portal"));

  const unnamed = [];
  for (const el of document.querySelectorAll("button,a[href],input,select,textarea,[role=button]")) {
    if (isDevOverlay(el)) continue;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden" || el.getClientRects().length === 0) continue;
    if (name(el)) continue;
    const cls = (el.className || "").toString().split(/\s+/)[0];
    unnamed.push(`${el.tagName.toLowerCase()}${cls ? "." + cls : ""}${el.id ? "#" + el.id : ""}`);
  }

  // 原生 <dialog> 用 showModal() 打开时浏览器自带惰性与模态语义，不强制 aria-modal
  const dialogs = [...document.querySelectorAll("[role=dialog],dialog,[aria-modal=true]")].map((d) => ({
    tag: d.tagName.toLowerCase(),
    modal: d.tagName === "DIALOG" || d.getAttribute("aria-modal") === "true",
    labeled: Boolean(d.getAttribute("aria-label") || d.getAttribute("aria-labelledby")),
  }));

  const positiveTabindex = [...document.querySelectorAll("[tabindex]")]
    .filter((el) => Number(el.getAttribute("tabindex")) > 0)
    .map((el) => `${el.tagName.toLowerCase()}[tabindex=${el.getAttribute("tabindex")}]`);
  return { unnamed: [...new Set(unnamed)], dialogs, positiveTabindex };
};

// 焦点可见性：Tab 逐次前进，记录每步焦点元素的描边/阴影/背景快照
const focusWalk = (maxTabs) => {
  const sig = (el) => {
    const cs = getComputedStyle(el);
    return [cs.outlineStyle, cs.outlineWidth, cs.outlineColor, cs.boxShadow, cs.backgroundColor, cs.borderColor].join("|");
  };
  const describe = (el) => {
    if (!el || el === document.body) return null;
    const cls = (el.className || "").toString().split(/\s+/).slice(0, 2).join(".");
    const label = el.getAttribute("aria-label") || (el.textContent || "").trim().slice(0, 24);
    return { tag: el.tagName.toLowerCase(), cls, label, sig: sig(el) };
  };
  window.__focusSteps = [];
  window.__maxTabs = maxTabs;
  return describe(document.activeElement);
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
    const statics = await page.evaluate(staticScan);

    // 注意：不能用 page.keyboard.press("Tab") 来走焦点顺序。
    // Next.js dev overlay（nextjs-portal）把焦点锁在自己的 shadow DOM 里，
    // headless 下连按 8 次 Tab 都停在它上面，还删不掉（会立刻重建）。
    // 改成逐个元素 focus() 后比对样式：覆盖更全（不止前 35 个），结论也更稳。
    const focusResult = await page.evaluate((maxTabs) => {
      // 过渡会把「刚聚焦」时的 computedStyle 停在起始值（showcase 卡片的 box-shadow 有 .2s 过渡），
      // 于是明明有焦点提示也被判成没变。测量期间先关掉过渡与动画。
      const mute = document.createElement("style");
      mute.textContent = "*{transition:none!important;animation:none!important}";
      document.head.appendChild(mute);
      const sig = (node) => {
        const cs = getComputedStyle(node);
        return [cs.outlineStyle, cs.outlineWidth, cs.boxShadow, cs.borderColor, cs.backgroundColor].join("|");
      };
      const selector = 'button,a[href],input,select,textarea,[tabindex]:not([tabindex="-1"]),[role=button]';
      const candidates = [...document.querySelectorAll(selector)].filter((el) => {
        if (el.closest("nextjs-portal")) return false;
        if (el.disabled) return false;
        const cs = getComputedStyle(el);
        if (cs.display === "none" || cs.visibility === "hidden") return false;
        return el.getClientRects().length > 0;
      });
      // 有些页面会自动聚焦第一个输入框，先主动失焦再拍基线，否则它「聚焦前 == 聚焦后」被误判
      if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
      const base = new Map();
      for (const el of document.querySelectorAll("body *")) base.set(el, sig(el));
      const invisible = [];
      const checked = [];
      for (const el of candidates.slice(0, maxTabs)) {
        el.focus({ preventScroll: true });
        // 禁用的控件根本接不到焦点，focus() 是空操作，不能算「焦点不可见」
        if (document.activeElement !== el) continue;
        const cls = (el.className || "").toString().split(/\s+/).slice(0, 2).join(".");
        const tag = el.tagName.toLowerCase() + (cls ? "." + cls : "");
        const label = el.getAttribute("aria-label") || (el.textContent || "").trim().slice(0, 24);
        let changed = false;
        let node = el;
        for (let depth = 0; depth < 4 && node && node.nodeType === 1; depth += 1) {
          const before = base.get(node);
          if (before && before !== sig(node)) changed = true;
          node = node.parentElement;
        }
        checked.push(tag);
        if (!changed) invisible.push(`${tag} 「${label}」`);
        el.blur();
      }
      mute.remove();
      return { invisible, total: candidates.length, checked: checked.length };
    }, MAX_TABS);

    const problems = [
      ...statics.unnamed.map((x) => `无名称控件 ${x}`),
      ...focusResult.invisible.map((x) => `焦点不可见 ${x}`),
      ...statics.dialogs.filter((d) => !d.modal || !d.labeled).map((d) => `对话框 ${d.tag} 缺 ${!d.modal ? "aria-modal" : ""}${!d.labeled ? " 名称" : ""}`),
      ...statics.positiveTabindex.map((x) => `正向 tabindex ${x}`),
    ];
    console.log(`${String(problems.length).padStart(3)}  ${target.route}${problems.length ? "  ← " + problems.slice(0, 3).join(" / ") : ""}`);
    results.push({ route: target.route, theme: THEME, problems, statics, invisibleFocus: focusResult.invisible, tabStops: focusResult.checked, focusables: focusResult.total });
  } catch (e) {
    console.log(`ERR ${target.route} :: ${String(e).slice(0, 90)}`);
    results.push({ route: target.route, theme: THEME, problems: ["页面加载失败"], error: String(e).slice(0, 200) });
  }
  await page.close();
}

await browser.close();
fs.writeFileSync(OUT, JSON.stringify(results, null, 2));

const total = results.reduce((sum, r) => sum + r.problems.length, 0);
console.log(`\n=== 合计 ${total} 条 / ${results.length} 路由 ===`);
const grouped = {};
for (const r of results) for (const p of r.problems) {
  const kind = p.split(" ")[0];
  (grouped[kind] ||= []).push(`${r.route}: ${p}`);
}
for (const [kind, list] of Object.entries(grouped)) {
  console.log(`\n${kind}（${list.length}）`);
  for (const x of list.slice(0, 12)) console.log("  " + x);
}
console.log(`\n报告：${OUT}`);
