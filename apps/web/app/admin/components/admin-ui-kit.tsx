"use client";

import { ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { X } from "lucide-react";

/**
 * 后台通用交互组件。
 * 全部遵循 admin-ui.css 里的 token，不接受页面自定义颜色。
 */

/* ---------------------------------------------------------------- Tabs */

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  ariaLabel = "页面分区",
  variant = "inline",
}: {
  tabs: Array<{ value: T; label: string; count?: number }>;
  value: T;
  onChange: (value: T) => void;
  ariaLabel?: string;
  /**
   * `nav` = 页内主导航（侧栏里已有同名子项，宽屏隐藏，窄屏抽屉关着时才有用）；
   * `inline` = 页面内部的次级切换（如配置方式），任何宽度都显示。
   */
  variant?: "nav" | "inline";
}) {
  return (
    <div className={`admin-tabs admin-tabs--${variant}`} role="tablist" aria-label={ariaLabel}>
      {tabs.map((tab) => (
        <button
          key={tab.value}
          type="button"
          role="tab"
          aria-selected={value === tab.value}
          className={value === tab.value ? "is-active" : ""}
          onClick={() => onChange(tab.value)}
        >
          {tab.label}
          {typeof tab.count === "number" && <b>{tab.count}</b>}
        </button>
      ))}
    </div>
  );
}

/* -------------------------------------------------------------- Drawer */

export function Drawer({
  open,
  title,
  description,
  onClose,
  footer,
  children,
  width,
}: {
  open: boolean;
  title: string;
  description?: string;
  onClose: () => void;
  footer?: ReactNode;
  children: ReactNode;
  width?: number;
}) {
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panelRef.current?.focus();
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previous;
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <>
      <div className="admin-drawer-scrim" role="presentation" onClick={onClose} />
      <div
        className="admin-drawer"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        style={width ? { width: `min(${width}px, 100vw)` } : undefined}
        ref={panelRef}
        tabIndex={-1}
      >
        <div className="admin-drawer__header">
          <div>
            <h2>{title}</h2>
            {description && <p>{description}</p>}
          </div>
          <button className="admin-drawer__close" type="button" onClick={onClose} aria-label="关闭">
            <X size={15} aria-hidden="true" />
          </button>
        </div>
        <div className="admin-drawer__body">{children}</div>
        {footer && <div className="admin-drawer__footer">{footer}</div>}
      </div>
    </>
  );
}

/* ------------------------------------------------------- ConfirmDialog */

export function ConfirmDialog({
  open,
  title,
  description,
  confirmText = "确认",
  cancelText = "取消",
  destructive = false,
  pending = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  description: string;
  confirmText?: string;
  cancelText?: string;
  destructive?: boolean;
  pending?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onCancel();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onCancel]);

  if (!open) return null;

  return (
    <div className="admin-confirm" role="presentation" onClick={onCancel}>
      <div
        className="admin-confirm__card"
        role="alertdialog"
        aria-modal="true"
        aria-label={title}
        onClick={(event) => event.stopPropagation()}
      >
        <h2>{title}</h2>
        <p>{description}</p>
        <div className="admin-confirm__actions">
          <button className="admin-secondary-button" type="button" onClick={onCancel} disabled={pending}>
            {cancelText}
          </button>
          <button
            className={`admin-primary-button${destructive ? " is-destructive" : ""}`}
            type="button"
            onClick={onConfirm}
            disabled={pending}
          >
            {pending ? "处理中…" : confirmText}
          </button>
        </div>
      </div>
    </div>
  );
}

/**
 * 命令式二次确认：`const confirm = useConfirm()`，调用 `confirm.ask({ ... })`，
 * 在页面里渲染一次 `confirm.node`。替代散落各页的 window.confirm。
 */
export function useConfirm() {
  const [request, setRequest] = useState<{
    title: string;
    description: string;
    confirmText?: string;
    destructive?: boolean;
    run: () => void | Promise<void>;
  } | null>(null);
  const [pending, setPending] = useState(false);

  async function confirm() {
    if (!request) return;
    setPending(true);
    try {
      await request.run();
    } finally {
      setPending(false);
      setRequest(null);
    }
  }

  const node = (
    <ConfirmDialog
      open={request !== null}
      title={request?.title ?? ""}
      description={request?.description ?? ""}
      confirmText={request?.confirmText}
      destructive={request?.destructive}
      pending={pending}
      onConfirm={() => void confirm()}
      onCancel={() => { if (!pending) setRequest(null); }}
    />
  );

  return { ask: setRequest, node, close: () => setRequest(null) };
}

/**
 * 单字段输入弹窗。替代 window.prompt —— 原生 prompt 在后台是不可样式化、
 * 且移动端容易被拦截的阻塞框。
 */
export function PromptDialog({
  open,
  title,
  description,
  label,
  placeholder,
  defaultValue = "",
  type = "text",
  confirmText = "保存",
  pending = false,
  onSubmit,
  onCancel,
}: {
  open: boolean;
  title: string;
  description?: string;
  label: string;
  placeholder?: string;
  defaultValue?: string;
  type?: "text" | "password" | "datetime-local" | "number";
  confirmText?: string;
  pending?: boolean;
  onSubmit: (value: string) => void;
  onCancel: () => void;
}) {
  const [value, setValue] = useState(defaultValue);
  const [touched, setTouched] = useState(false);

  useEffect(() => {
    if (open) {
      setValue(defaultValue);
      setTouched(false);
    }
  }, [open, defaultValue]);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onCancel();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onCancel]);

  if (!open) return null;

  const invalid = touched && !value.trim();

  return (
    <Drawer
      open={open}
      title={title}
      description={description}
      onClose={onCancel}
      footer={
        <>
          <button className="admin-secondary-button" type="button" onClick={onCancel} disabled={pending}>取消</button>
          <button
            className="admin-primary-button"
            type="button"
            disabled={pending || invalid}
            onClick={() => {
              setTouched(true);
              if (!value.trim()) return;
              onSubmit(value.trim());
            }}
          >
            {pending ? "处理中…" : confirmText}
          </button>
        </>
      }
    >
      <label>
        {label}
        <input
          type={type}
          value={value}
          placeholder={placeholder}
          autoFocus
          aria-invalid={invalid || undefined}
          onChange={(event) => { setValue(event.target.value); setTouched(true); }}
        />
      </label>
      {invalid && <p style={{ color: "var(--adm-red)", fontSize: "var(--adm-fs-caption1)", margin: "6px 0 0" }}>该字段不能为空。</p>}
    </Drawer>
  );
}

/* ---------------------------------------------------------------- Toast */

export type AdminToastState = { text: string; kind: "success" | "error" } | null;

export function useAdminToast() {
  const [toast, setToast] = useState<AdminToastState>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);

  function show(text: string, kind: "success" | "error" = "success") {
    if (timer.current) clearTimeout(timer.current);
    setToast({ text, kind });
    timer.current = setTimeout(() => setToast(null), 3200);
  }

  const node = toast ? (
    <div className={`admin-toast ${toast.kind === "error" ? "is-error" : "is-success"}`} role="status">
      {toast.text}
    </div>
  ) : null;

  return { show, node };
}

/* ----------------------------------------------------------- EmptyState */

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="admin-empty-action">
      <strong>{title}</strong>
      {description && <span>{description}</span>}
      {action}
    </div>
  );
}

/* ----------------------------------------------------------- Pagination */

export function Pagination({
  page,
  pageCount,
  total,
  pageSize,
  onPageChange,
  onPageSizeChange,
}: {
  page: number;
  pageCount: number;
  total: number;
  pageSize: number;
  onPageChange: (page: number) => void;
  onPageSizeChange?: (size: number) => void;
}) {
  const pages = useMemo(() => {
    const list: Array<number | "gap"> = [];
    if (pageCount <= 7) {
      for (let index = 1; index <= pageCount; index += 1) list.push(index);
      return list;
    }
    list.push(1);
    if (page > 3) list.push("gap");
    for (let index = Math.max(2, page - 1); index <= Math.min(pageCount - 1, page + 1); index += 1) list.push(index);
    if (page < pageCount - 2) list.push("gap");
    list.push(pageCount);
    return list;
  }, [page, pageCount]);

  return (
    <div className="admin-pagination">
      <span className="admin-pagination__info">
        共 {total} 条 · 第 {page} / {pageCount} 页
        {onPageSizeChange && (
          <select
            className="admin-toolbar__select"
            style={{ marginLeft: 10, height: 26 }}
            value={pageSize}
            onChange={(event) => onPageSizeChange(Number(event.target.value))}
            aria-label="每页条数"
          >
            {[10, 20, 50].map((size) => <option key={size} value={size}>{size} 条/页</option>)}
          </select>
        )}
      </span>
      <div className="admin-pagination__pages">
        <button type="button" onClick={() => onPageChange(page - 1)} disabled={page <= 1} aria-label="上一页">
          ‹
        </button>
        {pages.map((item, index) =>
          item === "gap" ? (
            <span key={`gap-${index}`} style={{ color: "var(--adm-label-3)", padding: "0 2px" }}>…</span>
          ) : (
            <button
              key={item}
              type="button"
              className={item === page ? "is-active" : ""}
              onClick={() => onPageChange(item)}
              aria-current={item === page ? "page" : undefined}
            >
              {item}
            </button>
          ),
        )}
        <button type="button" onClick={() => onPageChange(page + 1)} disabled={page >= pageCount} aria-label="下一页">
          ›
        </button>
      </div>
    </div>
  );
}
