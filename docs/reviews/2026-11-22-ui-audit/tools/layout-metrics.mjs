/**
 * 布局指标采集：注入页面执行，返回小字号 / 点击区过小 / 缺 alt / 内容被裁切 / 横向溢出等。
 *
 * 被 screenshot-audit.mjs（全站 44 路由）与 state-audit.mjs（条件渲染态）共用，
 * 保证「盲区页面」和「常规页面」用的是同一把尺子。
 */
export const metrics = () => {
  const de = document.documentElement;
  const small = [];
  const tinyTargets = [];
  const noAlt = [];
  const clipped = [];
  for (const el of Array.from(document.querySelectorAll("body *"))) {
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") continue;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) continue;
    const fs = parseFloat(cs.fontSize);
    const text = (el.textContent ?? "").trim();
    if (text && fs < 12 && el.children.length === 0) small.push(`${fs}px ${text.slice(0, 24)}`);
    if ((el.tagName === "BUTTON" || el.tagName === "A" || el.getAttribute("role") === "button") && (rect.height < 32 || rect.width < 32)) {
      tinyTargets.push(`${Math.round(rect.width)}x${Math.round(rect.height)} ${text.slice(0, 18)}`);
    }
    if (el.tagName === "IMG" && !el.hasAttribute("alt")) noAlt.push((el.getAttribute("src") ?? "").slice(-40));
    if (el.scrollWidth > el.clientWidth + 2 && cs.overflowX !== "auto" && cs.overflowX !== "scroll" && el.children.length > 0 && el !== document.body) {
      clipped.push(`${el.tagName}.${(el.className && typeof el.className === "string" ? el.className.split(" ")[0] : "").slice(0, 26)} +${el.scrollWidth - el.clientWidth}`);
    }
  }
  return {
    overflowX: de.scrollWidth - window.innerWidth,
    docHeight: de.scrollHeight,
    title: document.title,
    h1: document.querySelectorAll("h1").length,
    headings: Array.from(document.querySelectorAll("h1,h2,h3")).slice(0, 14).map((h) => `${h.tagName}:${(h.textContent ?? "").trim().slice(0, 30)}`),
    small: small.slice(0, 8),
    tinyTargets: tinyTargets.slice(0, 8),
    noAlt: noAlt.slice(0, 5),
    clipped: clipped.slice(0, 6),
    bodyBg: getComputedStyle(document.body).backgroundColor,
    font: getComputedStyle(document.body).fontFamily,
  };
};
