import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

import { alignShowcaseRows, DEFAULT_COLUMNS, DEFAULT_ROWS, MAX_COLUMNS, MAX_LIMIT, MAX_ROWS, normalizeShowcaseGrid } from "../../app/components/home-grid.ts";
import type { ShowcaseGrid } from "../../app/components/home-grid.ts";
import { showcaseDefaults, showcaseProjects } from "../../src/showcase-projects.ts";

test("showcase fallback provides eight honest inspiration cards and a playable video sample", () => {
  assert.equal(showcaseProjects.length, 8);
  assert.ok(showcaseProjects.every((project) => project.cover && project.process.length === 3 && project.prompt));
  assert.equal(showcaseProjects.find((project) => project.id === "magic-brush")?.previewUrl, "/samples/magic-brush.mp4");
  assert.ok(showcaseProjects.every((project) => !("likes" in project) && !("favorites" in project)));
});

test("showcase defaults keep the student gallery compact and reviewable", () => {
  assert.equal(showcaseDefaults.columns * showcaseDefaults.rows, 8);
  assert.equal(showcaseDefaults.requireReview, true);
});

test("grid constants fall back to 3×2 and cap at 6×3=18", () => {
  assert.equal(DEFAULT_COLUMNS, 3);
  assert.equal(DEFAULT_ROWS, 2);
  assert.equal(MAX_COLUMNS, 6);
  assert.equal(MAX_ROWS, 3);
  assert.equal(MAX_LIMIT, 18);
});

// 参数化运行时断言：直接调用导出的纯函数，而不是只做源码字符串匹配。
const normalizeCases: Array<{ label: string; columns: unknown; rows: unknown; expected: ShowcaseGrid }> = [
  { label: "3×2 → {3,2,6}", columns: 3, rows: 2, expected: { columns: 3, rows: 2, limit: 6 } },
  { label: "0×0 回退", columns: 0, rows: 0, expected: { columns: 3, rows: 2, limit: 6 } },
  { label: "-2×-2 回退", columns: -2, rows: -2, expected: { columns: 3, rows: 2, limit: 6 } },
  { label: "NaN×2 回退", columns: Number.NaN, rows: 2, expected: { columns: 3, rows: 2, limit: 6 } },
  { label: "Infinity×2 回退", columns: Number.POSITIVE_INFINITY, rows: 2, expected: { columns: 3, rows: 2, limit: 6 } },
  { label: "'abc'×null 回退", columns: "abc", rows: null, expected: { columns: 3, rows: 2, limit: 6 } },
  { label: "undefined×undefined 回退", columns: undefined, rows: undefined, expected: { columns: 3, rows: 2, limit: 6 } },
  { label: "999×999 → {6,3,18} 无超大请求", columns: 999, rows: 999, expected: { columns: 6, rows: 3, limit: 18 } },
  { label: "2.9×2.9 小数向下取整", columns: 2.9, rows: 2.9, expected: { columns: 2, rows: 2, limit: 4 } },
  { label: "6×3 → {6,3,18}", columns: 6, rows: 3, expected: { columns: 6, rows: 3, limit: 18 } },
  { label: "2×3 → {2,3,6}", columns: 2, rows: 3, expected: { columns: 2, rows: 3, limit: 6 } },
  { label: "'6'×2 字符串数字回退", columns: "6", rows: 2, expected: { columns: 3, rows: 2, limit: 6 } },
  { label: "true×2 布尔回退", columns: true, rows: 2, expected: { columns: 3, rows: 2, limit: 6 } },
  { label: "0.5×2 小于 1 回退", columns: 0.5, rows: 2, expected: { columns: 3, rows: 2, limit: 6 } },
  { label: "1×1 合法最小", columns: 1, rows: 1, expected: { columns: 1, rows: 1, limit: 1 } },
];

for (const item of normalizeCases) {
  test(`normalizeShowcaseGrid ${item.label}`, () => {
    assert.deepEqual(normalizeShowcaseGrid(item.columns, item.rows), item.expected);
  });
}

const alignCases: Array<{ label: string; count: number; columns: number; expected: number }> = [
  { label: "8 件 6 列 → 6 件 1 行（半行残缺消失）", count: 8, columns: 6, expected: 6 },
  { label: "8 件 3 列 → 6 件 2 行", count: 8, columns: 3, expected: 6 },
  { label: "4 件 3 列 → 3 件", count: 4, columns: 3, expected: 3 },
  { label: "2 件 3 列 → 2 件（单行不裁）", count: 2, columns: 3, expected: 2 },
  { label: "0 件 → 0 件", count: 0, columns: 3, expected: 0 },
  { label: "6 件 3 列 → 6 件", count: 6, columns: 3, expected: 6 },
  { label: "18 件 6 列 → 18 件（满格不裁）", count: 18, columns: 6, expected: 18 },
];

for (const item of alignCases) {
  test(`alignShowcaseRows ${item.label}`, () => {
    const items = Array.from({ length: item.count }, (_, index) => index);
    const result = alignShowcaseRows(items, item.columns);
    assert.equal(result.length, item.expected);
    assert.deepEqual(result, items.slice(0, item.expected));
    assert.ok(result.length <= item.columns || result.length % item.columns === 0, "剩余卡片必须整行");
  });
}

test("normalizeShowcaseGrid invariants hold across a wide integer range", () => {
  for (let columns = -5; columns <= 1000; columns += 7) {
    for (let rows = -5; rows <= 1000; rows += 13) {
      const grid = normalizeShowcaseGrid(columns, rows);
      assert.ok(grid.columns >= 1 && grid.columns <= MAX_COLUMNS, `columns out of range for ${columns}×${rows}`);
      assert.ok(grid.rows >= 1 && grid.rows <= MAX_ROWS, `rows out of range for ${columns}×${rows}`);
      assert.ok(grid.limit >= 1 && grid.limit <= MAX_LIMIT, `limit out of range for ${columns}×${rows}`);
      assert.equal(grid.limit, Math.min(MAX_LIMIT, grid.columns * grid.rows));
      assert.ok(Number.isInteger(grid.columns) && Number.isInteger(grid.rows) && Number.isInteger(grid.limit));
    }
  }
});

test("home showcase reads approved works and the organization display rule", async () => {
  const source = await readFile(new URL("../../app/components/student-showcase.tsx", import.meta.url), "utf8");
  const styles = await readFile(new URL("../../app/creative-island.css", import.meta.url), "utf8");
  assert.match(source, /getStudentAccess/);
  assert.match(source, /listShowcaseWorks/);
  assert.match(source, /nextGrid\.limit, "popular"/);
  assert.match(source, /"popular"/);
  assert.match(source, /works\/examples/);
  assert.match(source, /--showcase-columns/);
  assert.doesNotMatch(source, /gridTemplateColumns:/);
  assert.match(styles, /repeat\(var\(--showcase-columns,3\),minmax\(0,1fr\)\)/);
  assert.match(styles, /@media\s*\(max-width:560px\)/);
  assert.match(styles, /\.student-showcase__grid\{grid-template-columns:1fr\}/);
});

test("home showcase normalizes the backend grid and aligns every data path to full rows", async () => {
  const source = await readFile(new URL("../../app/components/student-showcase.tsx", import.meta.url), "utf8");
  const gridSource = await readFile(new URL("../../app/components/home-grid.ts", import.meta.url), "utf8");
  const styles = await readFile(new URL("../../app/creative-island.css", import.meta.url), "utf8");
  assert.match(gridSource, /export function normalizeShowcaseGrid\(columns: unknown, rows: unknown\)/);
  assert.match(gridSource, /export function alignShowcaseRows<T>/);
  // 撤回上一轮的固定 6 件实现，后台配置能力保留。
  assert.doesNotMatch(source, /clampHomeGrid|HOME_COLUMNS|HOME_ROWS/);
  assert.doesNotMatch(source, /showcaseLimit/);
  // setSettings 存净化后的 columns/rows，CSS 变量与请求参数同源。
  assert.match(source, /showcaseColumns: nextGrid\.columns/);
  assert.match(source, /showcaseRows: nextGrid\.rows/);
  assert.match(source, /"--showcase-columns": grid\.columns/);
  assert.match(source, /normalizeShowcaseGrid\(settings\.showcaseColumns, settings\.showcaseRows\)/);
  // 三条路径都在 slice 到 limit 之后按整行对齐。
  assert.match(source, /alignShowcaseRows\(items\.slice\(0, guestGrid\.limit\), guestGrid\.columns\)/);
  assert.match(source, /alignShowcaseRows\(fetched\.slice\(0, nextGrid\.limit\), nextGrid\.columns\)/);
  assert.match(source, /alignShowcaseRows\(showcaseProjects\.slice\(0, grid\.limit\), grid\.columns\)/);
  assert.doesNotMatch(source, /slice\(0, 8\)/);
  assert.doesNotMatch(source, /, 8, "popular"/);
  // 封面图绝对定位铺满，不再按 intrinsic 比例撑爆整行 grid item。
  assert.match(styles, /\.showcase-card__cover img \{ position:absolute; inset:0; width:100%; height:100%; object-fit:cover; \}/);
  assert.match(styles, /grid-auto-rows:1fr/);
  assert.match(styles, /-webkit-line-clamp:2/);
  assert.match(styles, /\.showcase-card \{ display:flex; flex-direction:column;/);
});

test("creative book remains visible on narrow screens", async () => {
  const styles = await readFile(new URL("../../app/creative-island.css", import.meta.url), "utf8");
  const narrowScreenRule = styles.match(/@media \(max-width:900px\) \{ \.kids-3d-scene[^\n]+/)?.[0];
  assert.ok(narrowScreenRule);
  assert.match(narrowScreenRule, /\.creative-book-canvas \{ display:block; \}/);
});
