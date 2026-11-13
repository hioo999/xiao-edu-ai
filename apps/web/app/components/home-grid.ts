/**
 * 首页网格净化与整行对齐（纯 TS，无 JSX / React / 浏览器 API）。
 *
 * 后台仍可覆盖首页列数 / 行数（任务书「保留 getStudentAccess 覆盖配置能力」）；
 * 本模块只负责把任意输入净化成安全值域，并在取回作品后按整行裁剪，
 * 避免第二行残缺。独立成 .ts 模块是因为 node --experimental-strip-types
 * 无法 import .tsx，这样 node:test 可以直接 import 两个纯函数做运行时断言。
 */

export const DEFAULT_COLUMNS = 3;
export const DEFAULT_ROWS = 2;
export const MAX_COLUMNS = 6;
export const MAX_ROWS = 3;
export const MAX_LIMIT = MAX_COLUMNS * MAX_ROWS;

export interface ShowcaseGrid {
  columns: number;
  rows: number;
  limit: number;
}

const DEFAULT_GRID: ShowcaseGrid = {
  columns: DEFAULT_COLUMNS,
  rows: DEFAULT_ROWS,
  limit: DEFAULT_COLUMNS * DEFAULT_ROWS,
};

/** 只接受有限的正数 number；字符串、布尔、null、NaN、Infinity 一律视为脏数据。 */
function toFiniteNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/**
 * 把后台（或脏数据）的列数 / 行数净化成三元组：
 * - 非 number / 非有限数（NaN / Infinity / 'abc' / '6' / true / null / undefined）、
 *   0、负数 → 整体回退 3×2=6；
 * - 合法值小数向下取整，列数上限 6、行数上限 3；
 * - limit = columns × rows，且硬上限 18，杜绝 `?limit=998001` 与 999 列。
 *
 * 返回三元组而非单个数字，调用方才能让 CSS 变量、请求参数和 .slice() 三处同源。
 */
export function normalizeShowcaseGrid(columns: unknown, rows: unknown): ShowcaseGrid {
  const parsedColumns = toFiniteNumber(columns);
  const parsedRows = toFiniteNumber(rows);
  if (
    parsedColumns === null ||
    parsedRows === null ||
    parsedColumns < 1 ||
    parsedRows < 1
  ) {
    return { ...DEFAULT_GRID };
  }
  const safeColumns = Math.min(MAX_COLUMNS, Math.max(1, Math.floor(parsedColumns)));
  const safeRows = Math.min(MAX_ROWS, Math.max(1, Math.floor(parsedRows)));
  return {
    columns: safeColumns,
    rows: safeRows,
    limit: Math.min(MAX_LIMIT, safeColumns * safeRows),
  };
}

/**
 * 取回作品后按整行裁剪：实际数量不足以填满网格时，去掉末尾残缺的一行。
 * count <= columns 时不裁剪（单行不存在「第二行不对」）。
 */
export function alignShowcaseRows<T>(items: T[], columns: number): T[] {
  const safeColumns = Number.isFinite(columns) ? Math.max(1, Math.floor(columns)) : DEFAULT_COLUMNS;
  if (items.length <= safeColumns) return items;
  return items.slice(0, Math.floor(items.length / safeColumns) * safeColumns);
}
