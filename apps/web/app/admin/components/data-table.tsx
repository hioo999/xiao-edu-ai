"use client";

import { CSSProperties, ReactNode, useMemo, useState } from "react";

import { Pagination } from "./admin-ui-kit";

export type DataTableColumn<T> = {
  key: string;
  header: ReactNode;
  /** grid 轨道，默认 minmax(0,1fr) */
  size?: string;
  render: (row: T, index: number) => ReactNode;
  /** 右对齐（数字、操作） */
  end?: boolean;
};

/** 最后一列若是普通数据列（不是「操作」），要取消 .admin-log-table 给末列的行内按钮排版。 */
function isDataCell<T>(columns: Array<DataTableColumn<T>>, index: number): boolean {
  return index === columns.length - 1 && columns[index].key !== "actions";
}

/**
 * 后台列表统一实现：一条表头 + 分页 + 可选的批量选择。
 * 用 grid 而非 table，是为了复用现有行内操作结构；同时补齐 ARIA 语义。
 */
export function DataTable<T>({
  rows,
  columns,
  rowKey,
  pageSize: initialPageSize = 20,
  empty,
  loading = false,
  loadingText = "正在读取…",
  selectable = false,
  selected = [],
  onSelectedChange,
  toolbar,
  rowActionsLabel = "操作",
}: {
  rows: T[];
  columns: Array<DataTableColumn<T>>;
  rowKey: (row: T) => string;
  pageSize?: number;
  empty?: ReactNode;
  loading?: boolean;
  loadingText?: string;
  selectable?: boolean;
  selected?: string[];
  onSelectedChange?: (keys: string[]) => void;
  toolbar?: ReactNode;
  rowActionsLabel?: string;
}) {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(initialPageSize);

  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const visible = useMemo(
    () => rows.slice((currentPage - 1) * pageSize, currentPage * pageSize),
    [rows, currentPage, pageSize],
  );

  const template = [
    selectable ? "30px" : null,
    ...columns.map((column) => column.size ?? "minmax(0,1fr)"),
  ].filter(Boolean).join(" ");
  const style = { "--log-cols": template } as CSSProperties;

  const pageKeys = visible.map(rowKey);
  const allChecked = pageKeys.length > 0 && pageKeys.every((key) => selected.includes(key));
  const someChecked = pageKeys.some((key) => selected.includes(key));

  function toggleAll() {
    if (!onSelectedChange) return;
    if (allChecked) onSelectedChange(selected.filter((key) => !pageKeys.includes(key)));
    else onSelectedChange(Array.from(new Set([...selected, ...pageKeys])));
  }

  function toggleOne(key: string) {
    if (!onSelectedChange) return;
    onSelectedChange(selected.includes(key) ? selected.filter((item) => item !== key) : [...selected, key]);
  }

  return (
    <>
      {toolbar}
      <p className="admin-scroll-hint" aria-hidden="true">左右滑动表格，查看状态与操作 →</p>
      <div className="admin-log-table" role="table" style={style} aria-label={rowActionsLabel}>
        <div className="admin-log-head" role="row">
          {selectable && (
            <span role="columnheader">
              <input
                type="checkbox"
                checked={allChecked}
                ref={(node) => { if (node) node.indeterminate = !allChecked && someChecked; }}
                onChange={toggleAll}
                aria-label="全选本页"
              />
            </span>
          )}
          {columns.map((column, index) => (
            <span
              role="columnheader"
              key={column.key}
              className={isDataCell(columns, index) ? "admin-log-cell" : undefined}
              style={column.end ? { textAlign: "right" } : undefined}
            >
              {column.header}
            </span>
          ))}
        </div>

        {loading && (
          <div role="row">
            <span role="cell" style={{ gridColumn: "1 / -1", color: "var(--adm-label-2)" }}>{loadingText}</span>
          </div>
        )}

        {!loading && rows.length === 0 && (
          <div className="admin-empty-action" role="row">
            <div role="cell">{empty ?? "暂无数据"}</div>
          </div>
        )}

        {!loading && visible.map((row, index) => {
          const key = rowKey(row);
          return (
            <div role="row" key={key}>
              {selectable && (
                <span role="cell">
                  <input
                    type="checkbox"
                    checked={selected.includes(key)}
                    onChange={() => toggleOne(key)}
                    aria-label="选择此行"
                  />
                </span>
              )}
              {columns.map((column, columnIndex) => (
                <span
                  role="cell"
                  key={column.key}
                  className={isDataCell(columns, columnIndex) ? "admin-log-cell" : undefined}
                  style={column.end ? { textAlign: "right" } : undefined}
                >
                  {column.render(row, index)}
                </span>
              ))}
            </div>
          );
        })}
      </div>

      {rows.length > pageSize && (
        <Pagination
          page={currentPage}
          pageCount={pageCount}
          total={rows.length}
          pageSize={pageSize}
          onPageChange={setPage}
          onPageSizeChange={(size) => { setPageSize(size); setPage(1); }}
        />
      )}
    </>
  );
}
