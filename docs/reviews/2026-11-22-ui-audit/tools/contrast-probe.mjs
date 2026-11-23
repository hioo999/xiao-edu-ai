/**
 * 对比度探针：注入页面执行，按 WCAG 相对亮度找「文字压背景」不足 AA 的元素。
 *
 * 被 contrast-audit.mjs（全站扫描）与 state-audit.mjs（条件渲染态）共用，
 * 两边判定口径必须一致，所以抽出来而不是各写一份。
 *
 * 已知边界（改脚本前先读）：
 *   1) 渐变 / background-image / 伪元素画的底色反推不出来 → risky:true，只作线索；
 *      要确定结论得看像素，见 pixel-contrast.mjs。
 *   2) 元素自身有 backdrop-filter 时，落地色取决于背后真实内容，同样标 risky。
 *   3) 只处理「直接包含文本节点」的元素，父级容器不算。
 */
export const probe = () => {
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
    // 给元素打一个临时句柄，pixel-contrast.mjs 靠它回到同一颗元素上截图像素取色
    el.setAttribute("data-uia", String(out.length));
    out.push({
      uia: out.length,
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
