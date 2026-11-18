"use client";

import { ReactNode, useCallback, useEffect, useSyncExternalStore } from "react";

export type AdminTheme = "light" | "dark";

const STORAGE_KEY = "admin-theme";
const listeners = new Set<() => void>();

/**
 * 后台主题默认明亮，不跟随系统。
 * 状态放在模块级 store 里：顶栏开关与 AdminThemeProvider 读的是同一份，
 * 不需要把 layout 的 children 变成客户端树。
 */
let currentTheme: AdminTheme = "light";

function applyTheme(theme: AdminTheme) {
  if (typeof document === "undefined") return;
  document.documentElement.dataset.adminTheme = theme;
}

function notify() {
  listeners.forEach((listener) => listener());
}

export function setAdminTheme(theme: AdminTheme, persist = true) {
  currentTheme = theme;
  if (persist && typeof localStorage !== "undefined") {
    try {
      localStorage.setItem(STORAGE_KEY, theme);
    } catch {
      /* 隐私模式下 localStorage 不可写，主题只在本次会话生效 */
    }
  }
  applyTheme(theme);
  notify();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function getSnapshot(): AdminTheme {
  return currentTheme;
}

function getServerSnapshot(): AdminTheme {
  return "light";
}

export function useAdminTheme() {
  const theme = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
  const toggle = useCallback(() => {
    setAdminTheme(theme === "light" ? "dark" : "light");
  }, [theme]);
  return { theme, setTheme: setAdminTheme, toggle };
}

/** 挂在 admin layout 上，让登录页和会话检查页也吃到已保存的主题。 */
export function AdminThemeProvider({ children }: { children: ReactNode }) {
  const { theme } = useAdminTheme();

  useEffect(() => {
    let saved: string | null = null;
    try {
      saved = localStorage.getItem(STORAGE_KEY);
    } catch {
      /* 同上，读不到就用默认明亮 */
    }
    if (saved === "dark" || saved === "light") setAdminTheme(saved, false);
    else applyTheme(currentTheme);
    return () => {
      if (typeof document !== "undefined") delete document.documentElement.dataset.adminTheme;
    };
  }, []);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  return <>{children}</>;
}
